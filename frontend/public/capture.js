class Capture extends AudioWorkletProcessor {
  constructor() {
    super()
    this.buffer = new Int16Array(Math.round(sampleRate * 0.032))
    this.offset = 0
  }

  process(inputs) {
    const mono = inputs[0]?.[0]
    if (!mono) return true
    for (const sample of mono) {
      const value = Math.max(-1, Math.min(1, sample))
      this.buffer[this.offset++] = value < 0 ? value * 32768 : value * 32767
      if (this.offset === this.buffer.length) {
        this.port.postMessage(this.buffer, [this.buffer.buffer])
        this.buffer = new Int16Array(Math.round(sampleRate * 0.032))
        this.offset = 0
      }
    }
    return true
  }
}
registerProcessor('capture', Capture)
