// AudioWorklet runs on the audio thread even when the diagnostics pane is busy.
// The AudioContext normally resamples to 16 kHz. Integrate sample intervals if
// a device forces a different context rate.
class VoiceTap extends AudioWorkletProcessor {
  constructor(){
    super()
    this.block=new Float32Array(4000)
    this.index=0
    this.width=sampleRate/16000
    this.remaining=this.width
    this.value=0
  }
  push(x){
    this.block[this.index++]=x
    if(this.index===4000){
      this.port.postMessage(this.block,[this.block.buffer])
      this.block=new Float32Array(4000)
      this.index=0
    }
  }
  process(inputs){
    const data=inputs[0]?.[0]
    if(!data)return true
    if(this.width===1){for(let i=0;i<data.length;i++)this.push(data[i]);return true}
    for(let i=0;i<data.length;i++){
      let left=1
      while(left>1e-8){
        const amount=Math.min(left,this.remaining)
        this.value+=amount*data[i];this.remaining-=amount;left-=amount
        if(this.remaining<1e-8){
          this.push(this.value/this.width)
          this.value=0;this.remaining=this.width
        }
      }
    }
    return true
  }
}
registerProcessor('voice-tap',VoiceTap)
