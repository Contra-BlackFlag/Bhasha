import { routeMono } from './audio'
import { canTransition, listenerChannel, microphoneError, other, TurnDetector,
  type Channel, type Language, type Speaker, type State } from './conversation'

export type Caption = { speaker: Speaker; original: string; translated: string; channel: Channel; target: Language }
export type View = {
  state: State; speaker: Speaker; level: number; message: string; caption: Caption | null;
  active: boolean; starting: boolean; canCorrect: boolean; canRepeat: boolean
}
export const initial: View = {state: 'Ready', speaker: 0, level: 0, message: '', caption: null,
  active: false, starting: false, canCorrect: false, canRepeat: false}

export class Session {
  private view = {...initial}
  private context?: AudioContext
  private microphone?: MediaStream
  private worklet?: AudioWorkletNode
  private input?: MediaStreamAudioSourceNode
  private socket?: WebSocket
  private timer?: number
  private playback?: AudioBufferSourceNode
  private playbackTimer?: number
  private disconnectPlayback?: () => void
  private detector = new TurnDetector()
  private previousAudio?: Int16Array
  private previousSpeaker: Speaker = 0
  private previousResult?: { audio: AudioBuffer; caption: Caption }
  private selected: [Language, Language] = ['hi', 'en']
  private epoch = 0
  private listenAfter = 0

  constructor(private notify: (view: View) => void) {}

  private update(change: Partial<View>) {
    if (change.state && !canTransition(this.view.state, change.state)) return
    if (change.state && change.state !== this.view.state) {
      this.microphone?.getAudioTracks().forEach(track => { track.enabled = change.state === 'Listening' })
    }
    this.view = {...this.view, ...change}
    this.notify(this.view)
  }

  async start(selected: [Language, Language], context: AudioContext) {
    if (this.view.starting || this.view.active) return
    this.selected = [...selected]
    this.context = context
    this.update({starting: true, message: ''})
    const token = ++this.epoch
    try {
      if (!navigator.mediaDevices?.getUserMedia || !context.audioWorklet) throw new Error('Microphone requires a secure origin.')
      if (context.destination.maxChannelCount < 2) {
        this.update({state: 'Error', starting: false, message: 'Stereo output is unavailable. Connect stereo earphones and test both sides.'})
        return
      }
      if (context.state !== 'running') await context.resume()
      if (token !== this.epoch) return
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: false},
      })
      if (token !== this.epoch) { stream.getTracks().forEach(track => track.stop()); return }
      this.microphone = stream
      await context.audioWorklet.addModule('/capture.js')
      if (token !== this.epoch) return
      this.input = context.createMediaStreamSource(stream)
      this.worklet = new AudioWorkletNode(context, 'capture')
      // The worklet emits PCM over its port and leaves its audio output silent.
      this.worklet.connect(context.destination)
      this.worklet.port.onmessage = ({data}: MessageEvent<Int16Array>) => {
        if (this.view.state !== 'Listening' || performance.now() < this.listenAfter) return
        const {rms, audio} = this.detector.push(data, context.sampleRate)
        this.update({level: Math.min(1, rms * 10)})
        if (audio) this.submit(audio, this.view.speaker)
      }
      this.input.connect(this.worklet)
      stream.getAudioTracks().forEach(track => track.addEventListener('ended', this.deviceChanged))
      navigator.mediaDevices.addEventListener('devicechange', this.deviceChanged)
      context.addEventListener('statechange', this.contextChanged)
      this.update({active: true, starting: false, state: 'Listening'})
    } catch (error) {
      if (token !== this.epoch) return
      this.end()
      this.update({state: 'Error', message: microphoneError(error)})
    }
  }

  private deviceChanged = () => {
    if (!this.view.active) return
    if (this.microphone?.getAudioTracks().every(track => track.readyState === 'ended')) {
      this.end()
      this.update({state: 'Error', message: 'The microphone disconnected. Reconnect it and start again.'})
    } else {
      this.pause('Audio devices changed. Confirm your earphones are connected before resuming.')
    }
  }

  private contextChanged = () => {
    if (this.view.active && this.context?.state !== 'running' &&
      !['Paused', 'Error'].includes(this.view.state)) {
      this.pause('Audio was interrupted. Check your output device and tap Resume.')
    }
  }

  select(speaker: Speaker) {
    if (this.view.state === 'Playing Audio') {
      this.epoch++
      this.closeSocket()
      this.stopPlayback()
      this.detector.reset()
      this.listenAfter = performance.now() + 250
      this.update({state: 'Listening', speaker, level: 0, message: 'Playback interrupted. Take your next turn.',
        canRepeat: !!this.previousResult, canCorrect: !!this.previousAudio})
      return
    }
    if (!['Listening', 'Paused', 'Error'].includes(this.view.state) || speaker === this.view.speaker) return
    this.detector.reset()
    this.update({speaker, level: 0})
  }

  private closeSocket() {
    window.clearTimeout(this.timer)
    const socket = this.socket
    this.socket = undefined
    if (socket) {
      socket.onopen = socket.onmessage = socket.onerror = socket.onclose = null
      socket.close()
    }
  }

  private submit(input: Int16Array | string, speaker: Speaker) {
    const correction = typeof input === 'string'
    if (!this.context || this.view.state !== (correction ? 'Paused' : 'Listening')) return
    this.closeSocket()
    if (!correction) {
      this.previousAudio = input
      this.previousSpeaker = speaker
      this.previousResult = undefined
    }
    this.update({
      state: correction ? 'Translating' : 'Recognising',
      speaker: correction ? this.view.speaker : speaker,
      level: 0,
      message: '',
      caption: correction ? this.view.caption : null,
      canCorrect: false,
      canRepeat: false,
    })
    let caption: Caption | undefined
    const socket = new WebSocket(new URL('/ws', location.href).href.replace(/^http/, 'ws'))
    socket.binaryType = 'arraybuffer'
    this.socket = socket
    const fail = (message: string) => {
      if (this.socket !== socket) return
      this.closeSocket()
      this.update({state: 'Error', message, canCorrect: !!this.previousAudio})
    }
    this.timer = window.setTimeout(() => fail('Processing timed out. Resume and try a shorter phrase.'), 45000)
    socket.onopen = () => {
      const metadata = {languages: this.selected, speaker}
      if (correction) {
        socket.send(JSON.stringify({...metadata, type: 'correction', text: input}))
      } else {
        socket.send(JSON.stringify({...metadata, type: 'turn', rate: this.context!.sampleRate}))
        socket.send(input)
      }
    }
    socket.onmessage = async ({data}) => {
      if (this.socket !== socket) return
      try {
        if (typeof data === 'string') {
          const event = JSON.parse(data)
          if (event.type === 'state' && event.state === 'Translating') this.update({state: event.state})
          if (event.type === 'result') caption = event as Caption
          if (event.type === 'error') fail(event.message)
          if (event.type === 'repeat') {
            this.closeSocket()
            this.update({
              state: 'Listening', message: event.message,
              caption: typeof event.original === 'string' ? event as Caption : this.view.caption,
              canCorrect: !!this.previousAudio, canRepeat: !!this.previousResult,
            })
          }
          return
        }
        if (!caption || caption.speaker !== speaker || caption.channel !== listenerChannel(speaker)) {
          throw new Error('Unexpected playback destination')
        }
        const decoded = await this.context!.decodeAudioData(data)
        if (this.socket !== socket) return
        await this.play(decoded, caption, !correction)
        if (this.socket === socket) this.closeSocket()
      } catch {
        fail('Audio playback failed. Check the selected output and resume.')
      }
    }
    socket.onerror = socket.onclose = () => fail('Connection to the local server was lost. Check that Docker is running, then resume.')
  }

  private async play(audio: AudioBuffer, caption: Caption, advance: boolean) {
    const context = this.context!
    const epoch = this.epoch
    this.update({state: 'Playing Audio', caption, level: 0, message: '', canCorrect: false, canRepeat: false})
    if (context.state !== 'running') await context.resume()
    if (epoch !== this.epoch) return
    if (context.destination.maxChannelCount < 2) throw new Error('Stereo output is unavailable')
    const source = context.createBufferSource()
    source.buffer = audio
    this.disconnectPlayback = routeMono(context, source, caption.channel)
    source.onended = () => {
      if (this.playback !== source) return
      this.releasePlayback()
      this.detector.reset()
      this.listenAfter = performance.now() + 250
      this.update({state: 'Listening', speaker: advance ? other(caption.speaker) : this.view.speaker,
        canCorrect: !!this.previousAudio, canRepeat: true})
    }
    this.playback = source
    this.previousResult = {audio, caption}
    source.start()
    this.playbackTimer = window.setTimeout(() => {
      if (this.playback !== source) return
      this.stopPlayback()
      this.update({state: 'Error', message: 'Playback stalled. Check your audio output and resume.'})
    }, audio.duration * 1000 + 3500)
  }

  private releasePlayback() {
    window.clearTimeout(this.playbackTimer)
    const playback = this.playback
    this.playback = undefined
    if (playback) playback.onended = null
    this.disconnectPlayback?.()
    this.disconnectPlayback = undefined
    return playback
  }

  private stopPlayback() {
    this.releasePlayback()?.stop()
  }

  pause(message = '') {
    if (!this.view.active) return
    this.epoch++
    this.closeSocket()
    this.stopPlayback()
    this.detector.reset()
    this.update({state: 'Paused', level: 0, message, canRepeat: false, canCorrect: false})
  }

  async resume() {
    if (!this.view.active || !['Paused', 'Error'].includes(this.view.state)) return
    const epoch = this.epoch
    try {
      if (this.context!.state !== 'running') await this.context!.resume()
      if (this.epoch !== epoch) return
      if (this.context!.destination.maxChannelCount < 2) throw new Error('Stereo output is unavailable')
      this.detector.reset()
      this.listenAfter = performance.now() + 250
      this.update({state: 'Listening', message: '', canRepeat: !!this.previousResult, canCorrect: !!this.previousAudio})
    } catch {
      if (epoch === this.epoch) this.update({state: 'Error', message: 'Stereo playback is unavailable. Check your output device and resume.'})
    }
  }

  correct() {
    if (this.view.state !== 'Listening' || !this.previousAudio) return
    this.detector.reset()
    this.submit(this.previousAudio, other(this.previousSpeaker))
  }

  correctTranscript(text: string) {
    const caption = this.view.caption
    if (!caption || !text.trim() || text.trim() === caption.original) return
    this.submit(text.trim(), caption.speaker)
  }

  async repeat() {
    if (this.view.state !== 'Listening' || !this.previousResult) return
    const {audio, caption} = this.previousResult
    try {
      await this.play(audio, caption, false)
    } catch {
      this.update({state: 'Error', message: 'Could not repeat the audio. Check your output device and resume.'})
    }
  }

  end() {
    this.epoch++
    this.closeSocket()
    this.stopPlayback()
    this.context?.removeEventListener('statechange', this.contextChanged)
    this.context = undefined
    this.worklet?.port.close()
    this.input?.disconnect()
    this.worklet?.disconnect()
    navigator.mediaDevices?.removeEventListener('devicechange', this.deviceChanged)
    this.microphone?.getTracks().forEach(track => {
      track.removeEventListener('ended', this.deviceChanged)
      track.stop()
    })
    this.worklet = this.input = this.microphone = undefined
    this.previousResult = this.previousAudio = undefined
    this.detector.reset()
    this.update(initial)
  }
}
