import assert from 'node:assert/strict'
const socket = new WebSocket(process.env.BIDI_URL || 'ws://127.0.0.1:9226/session')
const base = process.env.BHASHA_URL || 'http://127.0.0.1:3000'
await new Promise((resolve,reject) => {socket.onopen=resolve;socket.onerror=reject})
let next = 0
const pending = new Map()
socket.onmessage = ({data}) => {
  const response = JSON.parse(data)
  const call = pending.get(response.id)
  if (!call) return
  pending.delete(response.id)
  if(response.type==='error') call.reject(Error(JSON.stringify(response)))
  else call.resolve(response.result)
}
function send(method, params = {}) {
  const id = ++next
  return new Promise((resolve,reject)=>{pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params}))})
}
try {
  await send('session.new',{capabilities:{alwaysMatch:{acceptInsecureCerts:true}}})
  const {context} = await send('browsingContext.create',{type:'tab'})
  await send('script.addPreloadScript',{contexts:[context],functionDeclaration:`() => {
    window.fixtureStatus = 'preload';
    window.audioEvents = [];
    window.stereo = [];
    const NativeWorklet = window.AudioWorkletNode;
    const NativeSocket = window.WebSocket;
    window.WebSocket = class extends NativeSocket {
      send(data) {
        if (window.dropNextSocket) {
          window.dropNextSocket = false;
          this.close();
        } else if (this.readyState === NativeSocket.OPEN) super.send(data);
      }
    };
    const probeUrl = URL.createObjectURL(new Blob([
      "registerProcessor('stereo-audit', class extends AudioWorkletProcessor {" +
      "process(inputs) { const peaks = (inputs[0] || []).map(values => values.reduce((max,value) => Math.max(max,Math.abs(value)),0));" +
      "if(peaks.some(value => value > 0)) this.port.postMessage(peaks); return true; }})"
    ], {type: 'text/javascript'}));
    window.addEventListener('error', e => window.audioEvents.push(e.message));
    window.addEventListener('unhandledrejection', e => window.audioEvents.push(String(e.reason)));

    if (!navigator.mediaDevices) { window.fixtureStatus = 'no devices'; return; }

    let nextFixture;
    let audio;
    const NativeAudioContext = window.AudioContext;
    window.AudioContext = class extends NativeAudioContext {
      constructor(options) {
        super(options);
        window.appAudio = this;
        this.probeReady = this.audioWorklet.addModule(probeUrl);
        audio = new NativeAudioContext();
        window.fixtureResume = audio.resume();
      }
      createChannelMerger(count) {
        const merger = super.createChannelMerger(count);
        const peak = [0, 0];
        window.stereo.push(peak);
        this.probeReady.then(() => {
          if (this.state === 'closed') return;
          const probe = new NativeWorklet(this,'stereo-audit',{
            channelCount:2,channelCountMode:'explicit',channelInterpretation:'discrete'
          });
          probe.port.onmessage = ({data}) => data.forEach((p,i) => { peak[i] = Math.max(p,peak[i]); });
          merger.connect(probe).connect(this.destination);
        });
        return merger;
      }
      createBufferSource() {
        const source = super.createBufferSource();
        const start = source.start.bind(source);
        source.start = (...args) => {
          window.audioEvents.push(['start', this.currentTime, source.buffer?.duration]);
          return start(...args);
        };
        source.addEventListener('ended', () => window.audioEvents.push(['end', this.currentTime]));
        return source;
      }
    };
    window.AudioWorkletNode = class extends NativeWorklet {
      constructor(...args) {
        super(...args);
        window.frameCount = 0;
        window.peak = 0;
        this.port.addEventListener('message', ({data}) => {
          window.frameCount++;
          window.peak = Math.max(window.peak, ...data);
        });
      }
    };
    navigator.mediaDevices.getUserMedia = async () => {
      if (window.denyMic) throw new DOMException('Denied by test', 'NotAllowedError');
      window.fixtureStatus = 'getUserMedia';
      await window.fixtureResume;
      const response = await fetch('/api/voices/en/sample');
      const decoded = await audio.decodeAudioData(await response.arrayBuffer());
      const data = audio.createBuffer(1, decoded.length + Math.ceil(audio.sampleRate * 60), audio.sampleRate);
      data.copyToChannel(decoded.getChannelData(0), 0);
      window.fixtureStatus = 'decoded';
      const dest = audio.createMediaStreamDestination();
      nextFixture = () => {
        const source = audio.createBufferSource();
        source.buffer = data;
        source.connect(dest);
        source.start(audio.currentTime + .5);
      };
      window.playFixture = nextFixture;
      window.fixtureTrack = dest.stream.getAudioTracks()[0];
      nextFixture();
      window.fixtureStatus = 'return stream';
      return dest.stream;
    };
  }`})
  await send('browsingContext.navigate',{context,url:base,wait:'complete'})
  async function evaluate(expression, userActivation = false) {
    const value = await send('script.evaluate',{expression,target:{context},awaitPromise:true,userActivation})
    if(value.type==='exception') throw Error(JSON.stringify(value.exceptionDetails))
    return value.result.value
  }
  const sleep = () => new Promise(resolve=>setTimeout(resolve,350))
  const wait = async (expression, timeout=35000) => {
    const end = Date.now() + timeout
    while(Date.now() < end){ const value = await evaluate(expression); if(value) return value; await sleep() }
    throw Error(await evaluate('document.body.innerText + JSON.stringify({ fixtureStatus: window.fixtureStatus, frameCount: window.frameCount, peak: window.peak, clock: window.appAudio?.currentTime, audioState: window.appAudio?.state, audioEvents: window.audioEvents, selected: document.querySelector("#left-language")?.value})'))
  }
  async function checkMobile(live) {
    for (const width of [320, 390, 430]) {
      await send('browsingContext.setViewport', {context, viewport: {width, height: width === 320 ? 568 : 844}, devicePixelRatio: 2})
      assert.ok(await evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
      assert.ok(await evaluate("!document.body.innerText.toLowerCase().includes('models ready')"))
      const selector = live ? '.actions button' : '.participant select,.sound-test,.setup-action .primary';
      assert.ok(await evaluate(`Array.from(document.querySelectorAll('${selector}')).every(element=>element.getBoundingClientRect().height>=44)`))
      if (!live) {
        assert.ok(await evaluate("document.querySelector('.setup-action .primary').getBoundingClientRect().bottom <= innerHeight"))
      }
    }
  }
  await wait("Array.from(document.querySelectorAll('button')).some(b=>b.textContent.includes('Start conversation')&&!b.disabled)")
  await checkMobile(false)
  await evaluate("document.querySelector('#left-language').value = 'en'; document.querySelector('#left-language').dispatchEvent(new Event('change',{bubbles:true})); document.querySelector('#right-language').value = 'hi'; document.querySelector('#right-language').dispatchEvent(new Event('change',{bubbles:true}));")
  await evaluate("document.querySelector('[aria-label=\"Test left earbud\"]').click()",true)
  await wait("document.querySelector('[aria-label=\"Test left earbud\"]')?.innerText.includes('Replay test')")
  await evaluate("document.querySelector('[aria-label=\"Test right earbud\"]').click()",true)
  await wait("document.querySelector('[aria-label=\"Test right earbud\"]')?.innerText.includes('Replay test')")
  assert.ok(await evaluate("stereo[0][0]>0.001 && stereo[0][1]===0 && stereo[1][1]>0.001 && stereo[1][0]===0"))
  await evaluate("window.denyMic = true")
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('Start conversation')).click()",true)
  await wait("document.body.innerText.includes('Microphone access was denied')")
  await evaluate("window.denyMic = false")

  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('Start conversation')).click()",true)
  await wait("document.body.innerText.includes('Playing Audio') || !!document.querySelector('.captions')")
  await checkMobile(true)
  const captions = await wait("document.querySelector('.captions')?.innerText")
  assert.match(captions,/can you hear/i)
  assert.match(captions,/Translation · Hindi/)
  await wait("document.querySelector('.signal').innerText.includes('Participant 2')")
  assert.ok(await evaluate("fixtureTrack.enabled && stereo[2][1]>0.001 && stereo[2][0]===0"))
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('Edit original')).click()",true)
  await wait("!!document.querySelector('#caption-correction')")
  await evaluate(`const edit = document.querySelector('#caption-correction');
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(edit,'My name is Deepak.');
    edit.dispatchEvent(new Event('input',{bubbles:true}));`)
  await wait("Array.from(document.querySelectorAll('button')).some(b=>b.textContent.includes('Translate and play')&&!b.disabled)")
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('Translate and play')).click()",true)
  await wait("document.querySelector('.captions')?.innerText.includes('My name is Deepak.')")
  await wait("document.querySelector('.signal').innerText.includes('Participant 2')")

  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('Repeat audio')).click()",true)
  await wait("document.querySelector('.signal').innerText.toLowerCase().includes('playing audio')")
  assert.ok(await evaluate("fixtureTrack.enabled === false"))
  await evaluate("document.querySelector('[data-side=left] button').click()",true)
  await wait("document.querySelector('.signal').innerText.includes('Participant 1')")
  await wait("document.body.innerText.includes('Playback interrupted')")
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('Pause')).click()",true)
  await wait("document.querySelector('.signal').innerText.toLowerCase().includes('paused')")
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('Resume')).click()",true)
  await wait("document.querySelector('.signal').innerText.toLowerCase().includes('listening')")
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.trim()==='End').click()",true)
  assert.ok(await evaluate("document.body.innerText.includes('Start conversation')"))
  await wait("fixtureTrack.readyState==='ended' && appAudio.state==='closed'")
  await evaluate("document.querySelector('#right-language').value='en'; document.querySelector('#right-language').dispatchEvent(new Event('change',{bubbles:true})); window.dropNextSocket=true")
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('Start conversation')).click()",true)
  await wait("document.body.innerText.includes('Connection to the local server was lost')")
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('Resume')).click()",true)
  await wait("document.querySelector('.signal').innerText.toLowerCase().includes('listening')")
  await evaluate("window.playFixture()")
  await wait("document.querySelector('.signal').innerText.includes('Participant 2')")
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('Correct last speaker')).click()",true)
  await wait("document.querySelector('.signal').innerText.includes('Participant 1')")
  assert.ok(await evaluate("stereo.at(-1)[0]>0.001 && stereo.at(-1)[1]===0"))
  await evaluate("fixtureTrack.stop()")
  await wait("fixtureTrack.readyState==='ended'")
  await evaluate("navigator.mediaDevices.dispatchEvent(new Event('devicechange'))")
  await wait("document.body.innerText.includes('The microphone disconnected')")
  console.log(captions)
  console.log('Browser checks passed for digital stereo, microphone denial and recovery, translation, speaker and caption correction, socket and device loss, interrupted playback, repeat, pause, resume and cleanup.')
} finally {
  await send('session.end').catch(()=>{})
  socket.close()
}
