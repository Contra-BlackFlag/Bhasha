import { channelIndex, type Channel, type Language } from './conversation.ts'

export function routeMono(context: AudioContext, source: AudioNode, channel: Channel) {
  const mono = context.createGain()
  mono.channelCount = 1
  mono.channelCountMode = 'explicit'
  const stereo = context.createChannelMerger(2)
  source.connect(mono)
  mono.connect(stereo, 0, channelIndex(channel))
  stereo.connect(context.destination)
  return () => { source.disconnect(); mono.disconnect(); stereo.disconnect() }
}

export async function earbudTone(context: AudioContext, channel: Channel) {
  if (context.destination.maxChannelCount < 2) throw new Error('Stereo output is unavailable.')
  if (context.state !== 'running') await context.resume()
  const oscillator = context.createOscillator()
  const gain = context.createGain()
  const now = context.currentTime
  oscillator.frequency.value = channel === 'left' ? 440 : 660
  gain.gain.setValueAtTime(0, now)
  gain.gain.linearRampToValueAtTime(0.18, now + 0.045)
  gain.gain.setValueAtTime(0.18, now + 0.32)
  gain.gain.linearRampToValueAtTime(0, now + 0.47)
  oscillator.connect(gain)
  const disconnect = routeMono(context, gain, channel)
  await new Promise<void>((resolve, reject) => {
    const cleanup = () => { oscillator.onended = null; oscillator.disconnect(); disconnect() }
    const timeout = window.setTimeout(() => {
      oscillator.stop()
      cleanup()
      reject(new Error('Earbud test stalled.'))
    }, 4000)
    oscillator.onended = () => { window.clearTimeout(timeout); cleanup(); resolve() }
    oscillator.start(now)
    oscillator.stop(now + 0.48)
  })
}

export async function earbudVoice(context: AudioContext, channel: Channel, language: Language) {
  if (context.destination.maxChannelCount < 2) throw new Error('Stereo output is unavailable.')
  if (context.state !== 'running') await context.resume()
  const response = await fetch(`/api/voices/${language}/sample`, {signal: AbortSignal.timeout(5000)})
  if (!response.ok) throw new Error('Voice sample unavailable.')
  const source = context.createBufferSource()
  source.buffer = await context.decodeAudioData(await response.arrayBuffer())
  const disconnect = routeMono(context, source, channel)
  await new Promise<void>((resolve, reject) => {
    const timeout = window.setTimeout(() => {
      source.onended = null
      source.stop()
      disconnect()
      reject(new Error('Voice sample playback stalled.'))
    }, (source.buffer!.duration + 3.5) * 1000)
    source.onended = () => {
      window.clearTimeout(timeout)
      disconnect()
      resolve()
    }
    source.start()
  })
}
