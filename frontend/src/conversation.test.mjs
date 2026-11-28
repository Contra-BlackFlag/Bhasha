import test from 'node:test'
import assert from 'node:assert/strict'
import { canTransition, channelIndex, listenerChannel, microphoneError, TurnDetector } from './conversation.ts'

test('the listener is always the opposite stereo channel', () => {
  assert.equal(channelIndex(listenerChannel(0)), 1)
  assert.equal(channelIndex(listenerChannel(1)), 0)
})

test('turn processing proceeds in order and playback must end before recognition', () => {
  const states = ['Ready', 'Listening', 'Recognising', 'Translating', 'Playing Audio', 'Listening']
  states.slice(1).forEach((state, index) => assert.ok(canTransition(states[index], state)))
  assert.equal(canTransition('Playing Audio', 'Recognising'), false)
  assert.equal(canTransition('Paused', 'Recognising'), false)
  assert.ok(canTransition('Paused', 'Translating'))
  assert.ok(canTransition('Recognising', 'Paused'))
  assert.ok(canTransition('Translating', 'Error'))
  assert.ok(canTransition('Error', 'Listening'))
})

test('permission and missing device errors show recovery instructions', () => {
  assert.match(microphoneError(new DOMException('', 'NotAllowedError')), /browser site settings/)
  assert.match(microphoneError(new DOMException('', 'NotFoundError')), /Connect a microphone/)
})

test('speech detector waits for sustained speech and trailing silence', () => {
  const detector = new TurnDetector()
  const rate = 16000
  const quiet = new Int16Array(512)
  const speech = new Int16Array(512).fill(2000)
  for (const frame of [...Array(10).fill(quiet), ...Array(15).fill(speech), ...Array(21).fill(quiet)]) {
    assert.equal(detector.push(frame, rate).audio, null)
  }
  assert.ok(detector.push(quiet, rate).audio.length > speech.length)
  assert.equal(detector.push(quiet, rate).audio, null)
})

test('the audio graph connects to exactly one merger input', async () => {
  const { routeMono } = await import('./audio.ts')
  for (const [channel, input] of [['left', 0], ['right', 1]]) {
    const calls = []
    const node = name => ({
      connect: (...args) => calls.push([name, ...args]),
      disconnect: () => {},
    })
    const source = node('source'), mono = node('mono'), merger = node('merger')
    const destination = node('destination')
    const context = {createGain: () => mono, createChannelMerger: count => {
      assert.equal(count, 2)
      return merger
    }, destination}
    routeMono(context, source, channel)()
    assert.deepEqual(calls, [['source', mono], ['mono', merger, 0, input], ['merger', destination]])
  }
})
