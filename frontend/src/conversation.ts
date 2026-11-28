export type Language = 'hi' | 'mr' | 'en'
export const languages = {
  hi: { name: 'Hindi', native: 'हिन्दी' },
  mr: { name: 'Marathi', native: 'मराठी' },
  en: { name: 'English', native: 'English' },
}
export type Speaker = 0 | 1
export type Channel = 'left' | 'right'
export type State = 'Ready' | 'Listening' | 'Recognising' | 'Translating' | 'Playing Audio' | 'Paused' | 'Error'
export const other = (speaker: Speaker): Speaker => speaker === 0 ? 1 : 0
export const channelIndex = (channel: Channel) => channel === 'left' ? 0 : 1
export const listenerChannel = (speaker: Speaker): Channel => speaker === 0 ? 'right' : 'left'

const transitions: Record<State, State[]> = {
  Ready: ['Listening', 'Error'],
  Listening: ['Recognising', 'Playing Audio', 'Paused', 'Error', 'Ready'],
  Recognising: ['Translating', 'Listening', 'Paused', 'Error', 'Ready'],
  Translating: ['Playing Audio', 'Listening', 'Paused', 'Error', 'Ready'],
  'Playing Audio': ['Listening', 'Paused', 'Error', 'Ready'],
  Paused: ['Listening', 'Translating', 'Error', 'Ready'],
  Error: ['Listening', 'Paused', 'Ready'],
}
export const canTransition = (from: State, to: State) => from === to || transitions[from].includes(to)

export function microphoneError(error: unknown) {
  switch (error instanceof Error ? error.name : '') {
    case 'NotAllowedError': return 'Microphone access was denied. Allow it in your browser site settings and try again.'
    case 'NotFoundError': return 'No microphone was found. Connect a microphone and try again.'
    case 'NotReadableError': return 'The microphone is unavailable. Close other apps using it and try again.'
    default: return 'Could not start audio. Use an up-to-date browser on localhost or HTTPS and check your audio devices.'
  }
}

export class TurnDetector {
  private noise = 0.004
  private preRoll: Int16Array[] = []
  private frames: Int16Array[] = []
  private loud = 0
  private quiet = 0

  reset() {
    this.preRoll = []
    this.frames = []
    this.loud = this.quiet = 0
  }

  push(samples: Int16Array, rate: number) {
    const rms = Math.sqrt(samples.reduce((sum, x) => sum + (x / 32768) ** 2, 0) / samples.length)
    const voiced = rms > Math.max(0.007, this.noise * 3)
    const ms = samples.length * 1000 / rate
    if (!this.frames.length) {
      if (!voiced) this.noise = this.noise * 0.97 + rms * 0.03
      this.preRoll.push(samples)
      if (this.preRoll.length > 8) this.preRoll.shift()
      this.loud = voiced ? this.loud + ms : 0
      if (this.loud >= 100) this.frames = this.preRoll.slice()
    } else {
      this.frames.push(samples)
      this.quiet = voiced ? 0 : this.quiet + ms
      if (voiced) this.loud += ms
      if (this.quiet >= 680 || this.frames.length * ms >= 11000) {
        const frames = this.frames
        const enough = this.loud >= 220
        this.reset()
        if (!enough) return {rms, audio: null}
        const audio = new Int16Array(frames.length * samples.length)
        frames.forEach((frame, index) => audio.set(frame, index * samples.length))
        return {rms, audio}
      }
    }
    return {rms, audio: null}
  }
}
