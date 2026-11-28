import { StrictMode, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { AudioLines, Captions, ChevronDown, CircleAlert, Headphones, Mic, Pause, Play,
  RotateCcw, Square, Volume2 } from 'lucide-react'
import { earbudTone, earbudVoice } from './audio'
import { languages, type Channel, type Language, type Speaker } from './conversation'
import { initial, Session } from './session'
import './style.css'

type Readiness = {state: 'loading' | 'ready' | 'error'; message: string}
const sides = ['Left', 'Right'] as const
const bars = [7, 13, 20, 11, 28, 36, 23, 42, 28, 17, 33, 48, 28, 16, 33, 23, 39, 23, 13, 26, 16, 11, 6]

function App() {
  const [view, setView] = useState(initial)
  const session = useRef<Session | null>(null)
  if (!session.current) session.current = new Session(setView)
  const controller = session.current
  const audio = useRef<AudioContext | null>(null)
  const [selected, setSelected] = useState<[Language, Language]>(['hi', 'en'])
  const [readiness, setReadiness] = useState<Readiness>({state:'loading', message:'Connecting to the local server…'})
  const [tested, setTested] = useState<Channel[]>([])
  const [testing, setTesting] = useState<Channel | null>(null)
  const [testError, setTestError] = useState('')
  const [showCaptions, setShowCaptions] = useState(true)
  const [retryingModels, setRetryingModels] = useState(false)
  const [draft, setDraft] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    async function poll() {
      try {
        const response = await fetch('/api/models', {signal: AbortSignal.timeout(3000)})
        if (!response.ok) throw new Error()
        const data: Readiness = await response.json()
        if (current) setReadiness(data)
      } catch {
        if (current) setReadiness({state:'error', message:'Local server unreachable. Check that Docker Compose is running.'})
      }
    }
    void poll()
    const timer = window.setInterval(poll, 3500)
    return () => { current = false; window.clearInterval(timer) }
  }, [])

  useEffect(() => () => {
    controller.end()
    void audio.current?.close()
    audio.current = null
  }, [controller])

  function context() {
    if (!audio.current) audio.current = new AudioContext({latencyHint:'interactive'})
    return audio.current
  }

  async function test(channel: Channel) {
    setTesting(channel)
    setTestError('')
    try {
      if (readiness.state === 'ready') {
        await earbudVoice(context(), channel, selected[channel === 'left' ? 0 : 1])
      } else {
        await earbudTone(context(), channel)
      }
      setTested(previous => [...new Set([...previous, channel])])
    } catch {
      setTestError('Could not play the test. Connect stereo earphones and check your browser audio settings.')
    } finally {
      setTesting(null)
    }
  }

  async function retryModels() {
    setRetryingModels(true)
    try {
      const response = await fetch('/api/models/retry', {method: 'POST', signal: AbortSignal.timeout(5000)})
      if (response.ok) setReadiness(await response.json())
      else if (response.status !== 409) throw new Error('Retry failed')
    } catch {
      setReadiness({state: 'error', message: 'Could not retry model setup. Check that Docker is running and try again.'})
    } finally {
      setRetryingModels(false)
    }
  }

  function end() {
    setDraft(null)
    controller.end()
    const current = audio.current
    audio.current = null
    void current?.close().catch(() => {})
  }

  function start() {
    setTestError('')
    try {
      void controller.start(selected, context())
    } catch {
      setTestError('Audio is unavailable in this browser. Open Bhasha in a current browser on localhost.')
    }
  }

  const live = view.active
  const listening = view.state === 'Listening' && live
  const canPick = ['Listening', 'Playing Audio', 'Paused', 'Error'].includes(view.state)
  const receiving = view.state === 'Playing Audio' && view.caption ? (view.caption.speaker === 0 ? 1 : 0) : -1
  return (
    <div className="shell" data-live={live}>
      <header className="topbar"><div className="brand"><span className="mark"><AudioLines size={22} /></span>Bhasha</div></header>
      <main className="content">
        <div className="intro">
          <div className="eyebrow"><Headphones size={15}/> SHARED LISTENING</div>
          <h1>{live ? 'Conversation' : 'One device.\nTwo voices.'}</h1>
          <p>{live ? 'Speak one at a time. Tap a participant to choose who speaks next.' : 'Share a pair of stereo earphones and speak in your own language.'}</p>
        </div>

        <section className="participants" aria-label="Participants">
          {sides.map((side, i) => {
            const speaker = i as Speaker
            const channel = i === 0 ? 'left' : 'right'
            const active = live && view.speaker === i
            const locale = languages[selected[speaker]]
            return <article key={side} className="participant" data-side={channel} data-active={active || receiving === i}>
              <div className="participant-top">
                <div className="ear-icon" aria-hidden="true"><Headphones size={21}/><span>{side[0]}</span></div>
                <span className="side-label">{side} earbud</span>
              </div>
              <h2>Participant {i + 1}</h2>
              {live ? <div className="live-person">
                <span>{locale.native}{selected[speaker] !== 'en' && <small>{locale.name}</small>}</span>
                <button className="small-button" disabled={!canPick} aria-pressed={active} onClick={() => controller.select(speaker)}>
                  {receiving === i ? <Volume2 size={15}/> : <Mic size={15}/>}
                  {receiving === i ? 'Receiving audio' : active ? 'Selected speaker' : 'Select speaker'}
                </button>
              </div> : <>
                <label htmlFor={channel + '-language'}>Speaking language</label>
                <div className="select-wrap"><select disabled={view.starting || !!testing} id={channel + '-language'} value={selected[speaker]} onChange={e => {
                  const next: [Language, Language] = [...selected]
                  next[speaker] = e.target.value as Language
                  setSelected(next)
                }}>{Object.entries(languages).map(([code, lang]) => <option key={code} value={code}>{lang.native}{code !== 'en' ? ' · ' + lang.name : ''}</option>)}</select><ChevronDown size={16}/></div>
                <button className="sound-test" aria-label={testing === channel ? `Playing ${channel} earbud sample` : `Test ${channel} earbud`}
                  disabled={!!testing || view.starting} onClick={() => void test(channel)}>
                  <Volume2 size={16}/><span>{testing === channel ? 'Playing…' : tested.includes(channel) ? 'Replay test' : 'Test audio'}</span>
                </button>
              </>}
            </article>
          })}
        </section>

        {live ? <>
          <section className="signal" aria-label="Microphone activity">
            <div className="signal-label" role="status"><i data-live={listening}/>{view.state}</div>
            <div className="wave" aria-hidden="true">{bars.map((height, i) => <i key={i} style={{height: 4 + height * (listening ? Math.max(0.16, view.level) : view.state === 'Playing Audio' ? 0.55 : 0.12)}}/>)}</div>
            {listening && <p>Participant {view.speaker + 1} · {languages[selected[view.speaker]].name}</p>}
          </section>
          <div className="actions">
            <button className="small-button" onClick={() => {
              setDraft(null)
              if (view.state === 'Paused' || view.state === 'Error') void controller.resume()
              else controller.pause()
            }}>
              {view.state === 'Paused' || view.state === 'Error' ? <><Play size={16}/> Resume</> : <><Pause size={16}/> Pause</>}
            </button>
            <button className="small-button" disabled={!view.canRepeat} onClick={() => void controller.repeat()}><RotateCcw size={16}/> Repeat audio</button>
            <button className="small-button" disabled={!view.canCorrect || !listening} onClick={() => controller.correct()}>Correct last speaker</button>
            <button className="small-button" aria-pressed={showCaptions} disabled={draft !== null} onClick={() => setShowCaptions(value => !value)}><Captions size={16}/> Captions {showCaptions ? 'on' : 'off'}</button>
            <button className="small-button end" onClick={end}><Square size={14}/> End</button>
          </div>
          {showCaptions && view.caption && <section className="captions" aria-label="Last translated turn">
            <div>
              <h3>Original · {languages[selected[view.caption.speaker]].name}</h3>
              {draft === null || view.state !== 'Paused' ? <>
                <p lang={selected[view.caption.speaker]}>{view.caption.original}</p>
                <button className="small-button caption-action" disabled={!listening} onClick={() => {
                  setDraft(view.caption!.original)
                  controller.pause()
                }}>Edit original</button>
              </> : <form className="caption-form" onSubmit={event => {
                event.preventDefault()
                controller.correctTranscript(draft)
                setDraft(null)
              }}>
                <label htmlFor="caption-correction">Correct the original text</label>
                <textarea id="caption-correction" lang={selected[view.caption.speaker]} value={draft} maxLength={500}
                  onChange={event => setDraft(event.target.value)} rows={3} />
                <div>
                  <button className="small-button" disabled={!draft.trim() || draft.trim() === view.caption.original}>
                    Translate and play
                  </button>
                  <button type="button" className="small-button" onClick={() => {
                    setDraft(null)
                    void controller.resume()
                  }}>Cancel</button>
                </div>
              </form>}
            </div>
            <div><h3>Translation · {languages[view.caption.target].name}</h3><p lang={view.caption.target}>{view.caption.translated || 'Translation needs correction.'}</p></div>
          </section>}
        </> : <>
          {readiness.state !== 'ready' && <div className="readiness">
            <p role="status">{readiness.message}</p>
            {readiness.state === 'error' && <button className="small-button caption-action" disabled={retryingModels}
              onClick={() => void retryModels()}>{retryingModels ? 'Retrying…' : 'Retry model setup'}</button>}
          </div>}
          <div className="setup-action">
            <button className="primary" onClick={start} disabled={readiness.state !== 'ready' || !!testing || view.starting}>
              <Mic size={19}/>{view.starting ? 'Opening microphone…' : 'Start conversation'}
            </button>
            {view.starting && <button className="small-button caption-action" onClick={end}>Cancel</button>}
            <p><Headphones size={14}/> Check that each test plays in just one earbud.</p>
          </div>
        </>}
        {(testError || view.message) && <div className="notice" role="alert"><CircleAlert size={18}/>{testError || view.message}</div>}
      </main>
      <footer className="footer"><span>BHASHA</span><span>Local inference · Session-only audio</span></footer>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<StrictMode><App/></StrictMode>)
