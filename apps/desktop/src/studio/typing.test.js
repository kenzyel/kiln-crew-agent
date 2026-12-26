import {afterEach,beforeEach,expect,it,vi} from 'vitest'
import {typeReply} from './typing'

let p
beforeEach(()=>{
  vi.useFakeTimers()
  vi.stubGlobal('matchMedia',()=>({matches:false}))
  p=document.createElement('p')
  document.body.append(p)
})
afterEach(()=>{
  vi.useRealTimers()
  vi.unstubAllGlobals()
  p.remove()
})
it('reveals incoming tokens and reconciles final content',async()=>{
  const w=typeReply(p,document.body)
  w.append('Halo tim')
  vi.advanceTimersByTime(23)
  expect(p.textContent).toBe('Ha')
  w.append(' baru')
  const done=w.finish('Halo tim baru!')
  vi.runAllTimers()
  await done
  expect(p.textContent).toBe('Halo tim baru!')
  expect(p.hasAttribute('aria-busy')).toBe(false)
})
it('stops on cancellation without painting more characters',async()=>{
  const c=new AbortController()
  const done=typeReply(p,document.body,c.signal).finish('Pesan panjang lainnya')
  const partial=p.textContent
  c.abort()
  vi.runAllTimers()
  await done
  expect(p.textContent).toBe(partial)
})
it('honors reduced motion',async()=>{
  vi.stubGlobal('matchMedia',()=>({matches:true}))
  await typeReply(p,document.body).finish('Tampilkan langsung')
  expect(p.textContent).toBe('Tampilkan langsung')
})
