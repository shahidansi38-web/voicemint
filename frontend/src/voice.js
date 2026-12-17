// Browser turn detection with pre-roll and bounded PCM recording.
export class TurnDetector {
  constructor(rate) {
    this.rate = rate
    this.reset()
  }
  reset() {
    this.pre = []
    this.preLength = 0
    this.frames = []
    this.length = 0
    this.voiced = 0
    this.silent = 0
    this.onset = 0
    this.active = false
    this.manual = false
  }
  remember(frame) {
    this.pre.push(frame)
    this.preLength += frame.length
    while (this.pre.length > 1 && this.preLength - this.pre[0].length > this.rate * 0.28) {
      this.preLength -= this.pre.shift().length
    }
  }
  beginManual() {
    this.reset()
    this.active = true
    this.manual = true
  }
  finish() {
    const frames = this.frames
    const length = this.length
    const enough = this.manual ? length > this.rate * 0.15 : this.voiced >= this.rate * 0.18
    this.reset()
    return enough ? {type:'end', frames, length} : {type:'discard'}
  }
  push(frame, enabled, interrupting = false) {
    if (!enabled && !this.active) { this.reset(); return null }
    let square = 0
    for (const x of frame) square += x*x
    const loud = Math.sqrt(square / frame.length) >= (interrupting ? 0.048 : 0.018)
    if (!this.active) {
      this.remember(frame)
      this.onset = loud ? this.onset + frame.length : 0
      if (this.onset < this.rate * (interrupting ? 0.20 : 0.12)) return null
      this.active = true
      this.frames = this.pre
      this.length = this.preLength
      this.voiced = this.onset
      this.pre = []
      this.preLength = 0
      return {type:'start'}
    }
    this.frames.push(frame)
    this.length += frame.length
    this.voiced += loud ? frame.length : 0
    this.silent = loud ? 0 : this.silent + frame.length
    if (this.length >= this.rate * 20 ||
        (!this.manual && this.silent >= this.rate * 0.65)) return this.finish()
    return null
  }
}
export function toWav(frames, length, sampleRate) {
  const joined = new Float32Array(length)
  let offset = 0
  for (const f of frames) { joined.set(f,offset); offset += f.length }
  const buffer = new ArrayBuffer(44 + 2*length)
  const view = new DataView(buffer)
  const str=(pos,s)=>{for(let i=0;i<s.length;i++)view.setUint8(pos+i,s.charCodeAt(i))}
  str(0,'RIFF');view.setUint32(4,36+2*length,true);str(8,'WAVE');str(12,'fmt ')
  view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,1,true)
  view.setUint32(24,sampleRate,true);view.setUint32(28,sampleRate*2,true)
  view.setUint16(32,2,true);view.setUint16(34,16,true);str(36,'data')
  view.setUint32(40,2*length,true)
  for(let i=0;i<length;i++) { const s=Math.max(-1,Math.min(1,joined[i]));view.setInt16(44+i*2,s<0?s*32768:s*32767,true) }
  return new Blob([buffer],{type:'audio/wav'})
}
