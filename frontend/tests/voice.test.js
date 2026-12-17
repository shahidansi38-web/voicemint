import test from 'node:test'
import assert from 'node:assert/strict'
import {TurnDetector,toWav} from '../src/voice.js'
const rate=16000
const frame=(amplitude)=>new Float32Array(320).fill(amplitude)
test('hands-free onset and silence end with preroll',()=>{
 const vad=new TurnDetector(rate)
 for(let i=0;i<12;i++)assert.equal(vad.push(frame(0),true),null)
 let result
 for(let i=0;i<15;i++){const e=vad.push(frame(.1),true);if(e)result=e}
 assert.equal(result.type,'start')
 for(let i=0;i<40;i++){const e=vad.push(frame(0),true);if(e){result=e;break}}
 assert.equal(result.type,'end');assert.ok(result.length>rate*.5)
 assert.equal(vad.active,false)
})
test('speaking mode rejects weak echo and honors stronger speech',()=>{
 const vad=new TurnDetector(rate)
 for(let i=0;i<48;i++)assert.equal(vad.push(frame(.03),true,true),null)
 let ev=null
 for(let i=0;i<15;i++){const x=vad.push(frame(.1),true,true);if(x)ev=x}
 assert.equal(ev.type,'start')
})
test('manual and WAV',async()=>{
 const vad=new TurnDetector(rate);vad.beginManual()
 for(let i=0;i<12;i++)vad.push(frame(.03),false)
 const ev=vad.finish();assert.equal(ev.type,'end')
 const wav=toWav(ev.frames,ev.length,rate)
 const raw=new DataView(await wav.arrayBuffer())
 assert.equal(raw.getUint32(0,false),0x52494646)
 assert.equal(raw.getUint32(24,true),rate)
 assert.equal(raw.getUint32(40,true),ev.length*2)
})
test('recording cap and disabled reset',()=>{
 const vad=new TurnDetector(rate);vad.beginManual()
 let ev=null
 for(let i=0;i<1100;i++){const x=vad.push(frame(.03),false);if(x){ev=x;break}}
 assert.equal(ev.type,'end');assert.ok(ev.length<=rate*20+320)
 assert.equal(vad.push(frame(.1),false),null)
})

test('48 kHz automatic endpoint without false onset in silence',()=>{
 const vad=new TurnDetector(48000)
 const block=(a)=>new Float32Array(2048).fill(a)
 for(let i=0;i<30;i++)assert.equal(vad.push(block(.005),true),null)
 let onset
 for(let i=0;i<6;i++){const e=vad.push(block(.1),true);if(e)onset=e}
 assert.equal(onset.type,'start')
 let end
 for(let i=0;i<25;i++){const e=vad.push(block(0),true);if(e){end=e;break}}
 assert.equal(end.type,'end')
 assert.equal(vad.active,false)
})
test('reset discards old captured frames',()=>{
 const vad=new TurnDetector(rate);vad.beginManual()
 for(let i=0;i<15;i++)vad.push(frame(.1),true)
 vad.reset()
 assert.equal(vad.length,0)
 assert.equal(vad.active,false)
 assert.equal(vad.push(frame(0),true),null)
})
