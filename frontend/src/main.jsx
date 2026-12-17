import React, {useState,useRef,useEffect} from 'react'
import {createRoot} from 'react-dom/client'
import {TurnDetector,toWav} from './voice'
import './styles.css'

async function api(path, body, signal){
  const audio=body instanceof Blob
  const response=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':audio?body.type:'application/json'},body:audio?body:JSON.stringify(body),signal})
  if(!response.ok){let detail;try{detail=(await response.json()).detail}catch{}throw Error(typeof detail==='string'?detail:'Request failed ('+response.status+')')}
  return path==='speak'?response.arrayBuffer():response.json()
}
async function readEvents(body,signal,onEvent){
  const response=await fetch('/api/turn-stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal})
  if(!response.ok||!response.body)throw Error('Streaming conversation unavailable ('+response.status+')')
  const reader=response.body.getReader(), decoder=new TextDecoder()
  let pending='', done=false
  try{
    while(true){
      const item=await reader.read()
      if(item.done)break
      pending+=decoder.decode(item.value,{stream:true})
      const lines=pending.split('\n');pending=lines.pop()
      for(const line of lines)if(line.trim()){const event=JSON.parse(line);onEvent(event);if(event.event==='done')done=true}
    }
    pending+=decoder.decode()
    if(pending.trim()){const event=JSON.parse(pending);onEvent(event);if(event.event==='done')done=true}
    if(!done)throw Error('Conversation stream ended early')
  }finally{await reader.cancel().catch(()=>{})}
}
const markets={IN:'India',US:'United States',AE:'United Arab Emirates'}
const voices={warm:'Warm · American English',executive:'Executive · American English',british:'Professional · British English',indian:'Ananya · Indian English (Sarvam)'}
function App(){
  const [config,setConfig]=useState(null),[market,setMarket]=useState('IN'),[voice,setVoice]=useState('warm'),[mode,setMode]=useState('auto'),[status,setStatus]=useState('Idle'),[active,setActive]=useState(false),[consent,setConsent]=useState(false),[messages,setMessages]=useState([]),[input,setInput]=useState(''),[error,setError]=useState(''),[recording,setRecording]=useState(false),[micReady,setMicReady]=useState(false),[latency,setLatency]=useState(null),[llmMs,setLlmMs]=useState(null)
  const session=useRef(0),turn=useRef(0),live=useRef(false),controller=useRef(null),context=useRef(null),media=useRef(null),node=useRef(null),detector=useRef(null),source=useRef(null),history=useRef([]),phase=useRef('Idle'),bottom=useRef(null),settings=useRef({}),firstAudio=useRef(null)
  function phaseTo(s){phase.current=s;setStatus(s)}
  function append(role,content,id=null){
    const prior=history.current
    if(role==='assistant'&&id!==null&&prior.at(-1)?.turn===id&&prior.at(-1)?.role==='assistant'){
      history.current=[...prior.slice(0,-1),{...prior.at(-1),content:prior.at(-1).content+' '+content}]
    }else history.current=[...prior,{role,content,turn:id}]
    setMessages(history.current)
  }
  function cancelTurn(){
    turn.current++;controller.current?.abort();controller.current=null
    if(source.current){try{source.current.stop()}catch{}source.current=null}
  }
  function releaseMic(){
    if(node.current){node.current.port.onmessage=null;node.current.disconnect();node.current=null}
    media.current?.getTracks().forEach(t=>t.stop());media.current=null
    detector.current?.reset();detector.current=null;setMicReady(false);setRecording(false)
  }
  function stopSession(){
    session.current++;live.current=false;cancelTurn();releaseMic()
    context.current?.close().catch(()=>{});context.current=null
    setActive(false);phaseTo('Ended')
  }
  function beginTurn(){
    cancelTurn();const id=turn.current,c=new AbortController();controller.current=c
    return {id,c}
  }
  function valid(id,c){return live.current&&turn.current===id&&!c.signal.aborted}
  async function playAudio(buffer,text,id,c,started){
    if(!valid(id,c))return
    const ctx=context.current
    if(!ctx)throw Error('Audio context is unavailable')
    const decoded=await ctx.decodeAudioData(buffer)
    if(!valid(id,c))return
    await ctx.resume()
    if(!valid(id,c))return
    await new Promise((resolve,reject)=>{
      const audio=ctx.createBufferSource();audio.buffer=decoded;audio.connect(ctx.destination)
      source.current=audio
      const finish=()=>{c.signal.removeEventListener('abort',abort);try{audio.disconnect()}catch{}if(source.current===audio)source.current=null;resolve()}
      const abort=()=>{try{audio.stop()}catch{}finish()}
      audio.onended=finish;c.signal.addEventListener('abort',abort,{once:true})
      if(c.signal.aborted){abort();return}
      try{
        audio.start()
        append('assistant',text,id)
        phaseTo('Speaking')
        if(firstAudio.current!==id){firstAudio.current=id;setLatency(Math.round(performance.now()-started))}
      }catch(e){finish();reject(e)}
    })
  }
  // Progressive PCM playback: each network block is scheduled on the audio clock.
  async function playStream(text,id,c,started){
    if(!valid(id,c))return
    const ctx=context.current
    await ctx.resume()
    const response=await fetch('/api/speak-stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text,voice:settings.current.voice}),signal:c.signal})
    if(!response.ok||!response.body)throw Error('Cloud speech unavailable ('+response.status+')')
    const reader=response.body.getReader(), nodes=new Set()
    let next=ctx.currentTime+0.06, pending=new Uint8Array(0), first=true
    const abort=()=>{for(const node of nodes){try{node.stop()}catch{}};reader.cancel().catch(()=>{})}
    c.signal.addEventListener('abort',abort,{once:true})
    function schedule(data){
      if(!valid(id,c)||data.length<2)return
      const samples=data.length/2, audio=ctx.createBuffer(1,samples,24000)
      const channel=audio.getChannelData(0), view=new DataView(data.buffer,data.byteOffset,data.byteLength)
      for(let i=0;i<samples;i++)channel[i]=view.getInt16(i*2,true)/32768
      const node=ctx.createBufferSource();node.buffer=audio;node.connect(ctx.destination);nodes.add(node)
      node.onended=()=>{nodes.delete(node);try{node.disconnect()}catch{}}
      next=Math.max(next,ctx.currentTime+0.025);node.start(next);next+=audio.duration
      if(first){
        first=false;append('assistant',text,id);phaseTo('Speaking')
        if(firstAudio.current!==id){firstAudio.current=id;setLatency(Math.round(performance.now()-started))}
      }
    }
    try{
      while(valid(id,c)){
        const result=await reader.read();if(result.done)break
        const bytes=new Uint8Array(pending.length+result.value.length)
        bytes.set(pending);bytes.set(result.value,pending.length)
        const even=bytes.length-bytes.length%2
        if(even>=4800){schedule(bytes.subarray(0,even));pending=bytes.slice(even)}
        else pending=bytes
      }
      if(valid(id,c)&&pending.length>=2)schedule(pending.subarray(0,pending.length-pending.length%2))
      if(first&&valid(id,c))throw Error('Cloud speech returned no audio')
      while(valid(id,c)&&nodes.size)await new Promise(resolve=>setTimeout(resolve,30))
    }finally{c.signal.removeEventListener('abort',abort);abort()}
  }
  // Independent queues allow decoding/synthesis of the next chunk while the previous one plays.
  function speaker(id,c,started){
    let synth=Promise.resolve(), playback=Promise.resolve()
    return {
      add(text){
        if(!valid(id,c)||!text.trim())return
        if(settings.current.streamingSpeech){
          playback=playback.then(async()=>{if(valid(id,c)){phaseTo('Generating speech');await playStream(text,id,c,started)}})
          playback.catch(()=>{});return
        }
        const generated=synth.then(async()=>{
          if(!valid(id,c))return null
          if(phase.current!=='Speaking')phaseTo('Generating speech')
          return api('speak',{text,voice:settings.current.voice},c.signal)
        })
        synth=generated.catch(()=>{})
        playback=playback.then(async()=>{
          const buffer=await generated
          if(buffer&&valid(id,c))await playAudio(buffer,text,id,c,started)
        })
        playback.catch(()=>{})
      },
      async finish(){await playback}
    }
  }
  async function submit(text,blob){
    if(!live.current)return
    detector.current?.reset();setRecording(false)
    const {id,c}=beginTurn(), started=performance.now()
    setError('');setLatency(null);setLlmMs(null)
    try{
      if(blob){phaseTo('Transcribing');text=(await api('transcribe',blob,c.signal)).text}
      if(!valid(id,c))return
      if(!text?.trim()){phaseTo('Ready to listen');return}
      const previous=history.current.slice(-12).map(({role,content})=>({role,content}))
      append('user',text);setInput('');phaseTo('Thinking')
      const queue=speaker(id,c,started)
      let ending=false
      await readEvents({market:settings.current.market,history:previous,message:text},c.signal,event=>{
        if(!valid(id,c))return
        if(event.event==='speech')queue.add(event.text)
        if(event.event==='error')throw Error(event.message)
        if(event.event==='done'){
          ending=Boolean(event.ended);setLlmMs(event.llm_ms)
          if(ending)releaseMic()
        }
      })
      await queue.finish()
      if(!valid(id,c))return
      if(ending)stopSession()
      else phaseTo('Ready to listen')
    }catch(e){if(valid(id,c)){cancelTurn();setError(e.message);phaseTo('Ready to listen')}}
  }
  function onFrame(frame,sid){
    if(!live.current||session.current!==sid||!detector.current)return
    const current=phase.current
    // Hands-free barge-in is available during assistant speech or generation, but not while decoding a prior utterance.
    const enabled=settings.current.mode==='auto'&&current!=='Transcribing'&&current!=='Connecting'
    const event=detector.current.push(frame,enabled,current==='Speaking')
    if(!event)return
    if(event.type==='start'){cancelTurn();setRecording(true);phaseTo('Listening')}
    else{
      setRecording(false)
      if(event.type==='end')submit('',toWav(event.frames,event.length,context.current.sampleRate))
      else phaseTo('Ready to listen')
    }
  }
  async function setupMic(sid,ctx){
    const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true},video:false})
    if(session.current!==sid||!live.current){stream.getTracks().forEach(t=>t.stop());return}
    try{
      await ctx.audioWorklet.addModule('/capture-worklet.js')
      if(session.current!==sid||!live.current){stream.getTracks().forEach(t=>t.stop());return}
      const input=ctx.createMediaStreamSource(stream), worklet=new AudioWorkletNode(ctx,'voicemint-capture'), gain=ctx.createGain()
      gain.gain.value=0;input.connect(worklet);worklet.connect(gain);gain.connect(ctx.destination)
      media.current=stream;node.current=worklet;detector.current=new TurnDetector(ctx.sampleRate)
      worklet.port.onmessage=e=>onFrame(e.data,sid)
      setMicReady(true)
    }catch(e){stream.getTracks().forEach(t=>t.stop());throw e}
  }
  async function start(){
    stopSession();const sid=session.current;history.current=[];setMessages([]);setError('');setLatency(null);setLlmMs(null);live.current=true;setActive(true);phaseTo('Connecting')
    settings.current={market,voice,mode,streamingSpeech:Boolean(voice==='indian'||config?.speech?.streaming_tts)}
    try{
      const ctx=new AudioContext();context.current=ctx;await ctx.resume()
      try{await setupMic(sid,ctx)}catch(e){if(session.current===sid){setError('Microphone unavailable. You can still type responses. '+e.message)}}
      if(session.current!==sid||!live.current)return
      const {id,c}=beginTurn(),queue=speaker(id,c,performance.now())
      queue.add(config.market_openings?.[market]||config.opening);await queue.finish()
      if(valid(id,c))phaseTo('Ready to listen')
    }catch(e){if(session.current===sid&&live.current){setError(e.message);phaseTo('Ready to listen')}}
  }
  function manual(){
    if(!live.current||!detector.current)return
    if(recording){
      const event=detector.current.finish();setRecording(false)
      if(event.type==='end')submit('',toWav(event.frames,event.length,context.current.sampleRate));else phaseTo('Ready to listen')
    }else{cancelTurn();detector.current.beginManual();setRecording(true);phaseTo('Listening')}
  }
  useEffect(()=>{fetch('/api/config').then(r=>{if(!r.ok)throw Error('Configuration unavailable');return r.json()}).then(data=>{setConfig(data);if(data.voices?.includes('indian'))setVoice('indian')}).catch(e=>setError(e.message))},[])
  useEffect(()=>{bottom.current?.scrollIntoView({behavior:'smooth'})},[messages])
  useEffect(()=>()=>{live.current=false;session.current++;controller.current?.abort();media.current?.getTracks().forEach(t=>t.stop());context.current?.close().catch(()=>{})},[])
  return <div className="shell"><aside><div className="brand"><span className="mark">V</span><div>VoiceMint<small>by ANSI Technologies</small></div></div><nav><div className="selected">◉ Voice Lab</div></nav><div className="aside-note"><b>Private pilot</b><p>Browser audio only. Phone network disconnected.</p></div></aside><main><header><div><div className="eyebrow">VOICE INTELLIGENCE</div><h1>Conversation lab</h1><p>Speak naturally. Interrupt or ask a follow-up at any time.</p></div><span className="pill">● Browser pilot v0.5</span></header><div className="layout"><section className="panel session"><h2>Session settings</h2><label>Target market<select value={market} disabled={active} onChange={e=>{setConsent(false);setMarket(e.target.value);if(e.target.value==='IN'&&config?.voices?.includes('indian'))setVoice('indian');else if(voice==='indian')setVoice('warm')}}>{Object.entries(markets).map(([v,n])=><option value={v} key={v}>{n}</option>)}</select></label><label>Voice profile<select value={voice} disabled={active} onChange={e=>{setConsent(false);setVoice(e.target.value)}}>{Object.entries(voices).filter(([v])=>!config||config.voices?.includes(v)).map(([v,n])=><option key={v} value={v}>{n}</option>)}</select></label><label>Conversation mode<select value={mode} disabled={active} onChange={e=>setMode(e.target.value)}><option value="auto">Hands-free conversation</option><option value="manual">Push-to-talk fallback</option></select></label><p className="hint">Use headphones for reliable interruptions. Avoid real customer data in the pilot.</p><div className="check"><input type="checkbox" checked={consent} disabled={active} onChange={e=>setConsent(e.target.checked)}/><span>I agree to process my microphone audio and test conversation. {config?.external_inference?'Transcribed text is sent to the configured external language model.':''} {config?.speech?.external_audio?'Microphone audio is sent to Deepgram; Deepgram voices receive generated text.':''} {voice==='indian'?'Indian voice synthesis sends generated text to Sarvam.':''}</span></div><button className="primary" disabled={!config||!consent||active} onClick={start}>Start conversation</button><button className="secondary" disabled={!active} onClick={stopSession}>End session</button><div className="metric"><small>Last turn to first audio</small><strong>{latency===null?'—':latency+' ms'}</strong></div><div className="metric"><small>Last complete model response</small><strong>{llmMs===null?'—':llmMs+' ms'}</strong></div><div className="metric"><small>Speech engine</small><strong>{config?.speech?.engine||'local'}</strong></div><div className="metric"><small>Language model</small><strong>{config?.model||'—'}</strong></div></section><section className="panel dialogue"><div className="agent"><div className={'avatar '+(status==='Speaking'?'pulse':'')}>A</div><div><h2>{config?.market_agents?.[market]||'Alex'}</h2><p>ANSI AI business development</p></div><span className="status">{status}</span></div><div className="transcript">{messages.length===0?<div className="empty"><div className="orb">∿</div><h3>Ready when you are</h3><p>Start a session to test voice and interruption.</p></div>:messages.map((m,i)=><div className={'message '+m.role} key={i}><small>{m.role==='assistant'?(config?.market_agents?.[market]||'Alex')+' · AI':'You'}</small><p>{m.content}</p></div>)}<div ref={bottom}/></div>{error&&<div role="alert" className="error">{error}</div>}<div className="controls"><button className={'mic '+(recording?'recording':'')} disabled={!active||!micReady||status==='Connecting'||status==='Transcribing'} onClick={manual}>{recording?'■ Finish speech':'● Record manually'}</button><button className="secondary" disabled={!active||recording||status==='Ready to listen'} onClick={()=>{cancelTurn();phaseTo('Ready to listen')}}>Interrupt</button></div><form onSubmit={e=>{e.preventDefault();if(active&&input.trim())submit(input.trim())}}><input value={input} maxLength={2000} onChange={e=>setInput(e.target.value)} disabled={!active||recording} placeholder="Or type a response…" aria-label="Type a response"/><button disabled={!active||recording||!input.trim()} className="primary">Send</button></form><small className="hint">{mode==='auto'?'Hands-free voice activity detection and sentence-level audio.':'Push-to-talk fallback.'} No telephone calls are placed.</small></section></div></main></div>
}
createRoot(document.getElementById('root')).render(<App/>)
