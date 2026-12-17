import React, {useState,useRef,useEffect} from 'react'
import {createRoot} from 'react-dom/client'
import './styles.css'

async function api(path,body,signal){
  const audio=body instanceof Blob
  const response=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':audio?(body.type||'application/octet-stream'):'application/json'},body:audio?body:JSON.stringify(body),signal})
  if(!response.ok){let detail;try{detail=(await response.json()).detail}catch{}throw Error(typeof detail==='string'?detail:'Request failed ('+response.status+')')}
  return path==='speak'?response.blob():response.json()
}
const markets={IN:'India',US:'United States',AE:'United Arab Emirates'}
const voices={warm:'Warm · American English',executive:'Executive · American English',british:'Professional · British English'}
function App(){
 const [market,setMarket]=useState('IN'),[voice,setVoice]=useState('warm'),[status,setStatus]=useState('Idle'),[active,setActive]=useState(false),[consent,setConsent]=useState(false),[messages,setMessages]=useState([]),[input,setInput]=useState(''),[error,setError]=useState(''),[recording,setRecording]=useState(false),[latency,setLatency]=useState(null),[busy,setBusy]=useState(false)
 const playback=useRef(null),controller=useRef(null),rec=useRef(null),stream=useRef(null),version=useRef(0),timeout=useRef(null),url=useRef(null),history=useRef([]),live=useRef(false),busyRef=useRef(false),bottom=useRef(null)
 function clearAudio(){if(playback.current){playback.current.pause();playback.current=null}if(url.current){URL.revokeObjectURL(url.current);url.current=null}}
 function cancel(){version.current++;controller.current?.abort();clearAudio();clearTimeout(timeout.current);if(rec.current?.state==='recording'){rec.current.onstop=null;rec.current.stop()}stream.current?.getTracks().forEach(t=>t.stop());stream.current=null;setRecording(false);busyRef.current=false;setBusy(false)}
 function end(){cancel();live.current=false;setActive(false);setStatus('Ended')}
 function append(role,content){history.current=[...history.current,{role,content}];setMessages(history.current)}
 async function speak(text,id,signal){
   setStatus('Generating speech'); const blob=await api('speak',{text,voice},signal)
   if(id!==version.current)return
   clearAudio();url.current=URL.createObjectURL(blob);const a=new Audio(url.current);playback.current=a;a.onended=()=>{if(id===version.current){clearAudio();setStatus(live.current?'Ready to listen':'Ended')}};a.onerror=()=>{setError('Audio playback failed');setStatus('Ready to listen')};setStatus('Speaking');await a.play()
 }
 async function start(){cancel();history.current=[];setMessages([]);setError('');setLatency(null);live.current=true;setActive(true);const id=version.current;const c=new AbortController();controller.current=c;try{const cfg=await fetch('/api/config',{signal:c.signal}).then(r=>{if(!r.ok)throw Error('Configuration unavailable');return r.json()});if(id!==version.current)return;append('assistant',cfg.opening);await speak(cfg.opening,id,c.signal)}catch(e){if(id===version.current){setError(e.message);setStatus('Ready to listen')}}}
 async function submit(text,blob){
   if(!live.current||busyRef.current)return
   cancel();const id=version.current;const c=new AbortController();controller.current=c;busyRef.current=true;setBusy(true);setError('')
   try{if(blob){setStatus('Transcribing');text=(await api('transcribe',blob,c.signal)).text}
     if(id!==version.current)return
     if(!text?.trim()){setStatus('Ready to listen');setError('No speech detected. Please try again.');return}
     const previous=history.current.slice(-20);append('user',text);setInput('');setStatus('Thinking')
     const result=await api('turn',{market,history:previous,message:text},c.signal)
     if(id!==version.current)return;append('assistant',result.text);setLatency(result.llm_ms)
     if(result.ended){live.current=false;setActive(false)}
     await speak(result.text,id,c.signal)
   }catch(e){if(id===version.current){setError(e.message);setStatus(live.current?'Ready to listen':'Ended')}}finally{if(id===version.current){busyRef.current=false;setBusy(false)}}
 }
 async function record(){
   if(!active||busy)return
   if(recording){rec.current?.stop();return}
   cancel();const id=version.current;setError('')
   try{const s=await navigator.mediaDevices.getUserMedia({audio:true});if(id!==version.current||!live.current){s.getTracks().forEach(t=>t.stop());return}stream.current=s;const r=new MediaRecorder(s);rec.current=r;const chunks=[];r.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};r.onstop=()=>{clearTimeout(timeout.current);s.getTracks().forEach(t=>t.stop());stream.current=null;setRecording(false);if(id===version.current)submit('',new Blob(chunks,{type:r.mimeType}))};r.start();setRecording(true);setStatus('Listening');timeout.current=setTimeout(()=>{if(r.state==='recording')r.stop()},30000)}catch(e){stream.current?.getTracks().forEach(t=>t.stop());setError('Microphone unavailable: '+e.message);setStatus('Ready to listen')}
 }
 useEffect(()=>{bottom.current?.scrollIntoView({behavior:'smooth'})},[messages])
 useEffect(()=>()=>{controller.current?.abort();clearTimeout(timeout.current);stream.current?.getTracks().forEach(t=>t.stop());clearAudio()},[])
 return <div className="shell"><aside><div className="brand"><span className="mark">V</span><div>VoiceMint<small>by ANSI Technologies</small></div></div><nav><div className="selected">◉ Voice Lab</div></nav><div className="aside-note"><b>Private pilot</b><p>Browser audio only. Phone network disconnected.</p></div></aside><main><header><div><div className="eyebrow">VOICE INTELLIGENCE</div><h1>Conversation lab</h1><p>Test the ANSI AI business development agent.</p></div><span className="pill">● Browser sandbox</span></header><div className="layout"><section className="panel session"><h2>Session settings</h2><label>Target market<select value={market} disabled={active||busy||status==='Speaking'||status==='Generating speech'} onChange={e=>setMarket(e.target.value)}>{Object.entries(markets).map(([v,n])=><option value={v} key={v}>{n}</option>)}</select></label><label>Voice profile<select value={voice} disabled={active||busy||status==='Speaking'||status==='Generating speech'} onChange={e=>setVoice(e.target.value)}>{Object.entries(voices).map(([v,n])=><option key={v} value={v}>{n}</option>)}</select></label><div className="check"><input type="checkbox" checked={consent} disabled={active} onChange={e=>setConsent(e.target.checked)}/><span>I agree to process my microphone audio for this test session.</span></div><button className="primary" disabled={!consent||active||status==='Speaking'||status==='Generating speech'} onClick={start}>Start conversation</button><button className="secondary" disabled={!active&&status!=='Speaking'&&status!=='Generating speech'} onClick={end}>End session</button><div className="metric"><small>Last language model response</small><strong>{latency===null?'—':latency+' ms'}</strong></div><div className="metric"><small>Phone connectivity</small><strong>Disabled</strong></div></section><section className="panel dialogue"><div className="agent"><div className={'avatar '+(status==='Speaking'?'pulse':'')}>A</div><div><h2>Alex</h2><p>ANSI AI business development</p></div><span className="status">{status}</span></div><div className="transcript">{messages.length===0?<div className="empty"><div className="orb">∿</div><h3>Ready when you are</h3><p>Start a session to hear the agent and test its responses.</p></div>:messages.map((m,i)=><div className={'message '+m.role} key={i}><small>{m.role==='assistant'?'Alex · AI':'You'}</small><p>{m.content}</p></div>)}<div ref={bottom}/></div>{error&&<div role="alert" className="error">{error}</div>}<div className="controls"><button className={'mic '+(recording?'recording':'')} disabled={!active||busy} onClick={record}>{recording?'■ Stop recording':'● Record response'}</button><button className="secondary" disabled={status!=='Speaking'&&status!=='Generating speech'} onClick={()=>{cancel();setStatus(live.current?'Ready to listen':'Ended')}}>Interrupt audio</button></div><form onSubmit={e=>{e.preventDefault();if(input.trim())submit(input.trim())}}><input value={input} maxLength={2000} onChange={e=>setInput(e.target.value)} disabled={!active||busy||recording} placeholder="Or type a response…" aria-label="Type a response"/><button disabled={!active||busy||recording||!input.trim()} className="primary">Send</button></form><small className="hint">Push-to-talk · Audio is processed locally when local models are configured. No telephone calls are placed.</small></section></div></main></div>
}
createRoot(document.getElementById('root')).render(<App/>)
