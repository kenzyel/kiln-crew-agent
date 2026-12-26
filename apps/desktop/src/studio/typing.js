// Keep history instant. Only pace new agent replies and incoming SSE chunks.
export function typeReply(p, timeline, signal) {
  let text = '', shown = 0, timer, closed = false, done
  const finished = new Promise(resolve => { done = resolve })
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)')
  function stop() {
    clearTimeout(timer)
    signal?.removeEventListener('abort', stop)
    p.removeAttribute('data-typing')
    p.removeAttribute('aria-busy')
    done()
  }
  function tick() {
    timer = undefined
    if (!p.isConnected || signal?.aborted) return stop()
    const follow = timeline.scrollHeight - timeline.scrollTop - timeline.clientHeight < 75
    const remaining = text.length - shown
    shown = motion.matches || document.hidden ? text.length :
      Math.min(text.length, shown + Math.max(2, Math.ceil(remaining / 26)))
    if (shown < text.length && /[\uD800-\uDBFF]/.test(text[shown - 1])) shown++
    p.textContent = text.slice(0, shown)
    if (follow) timeline.scrollTop = timeline.scrollHeight
    if (shown < text.length) timer = setTimeout(tick, 23)
    else if (closed) stop()
  }
  p.dataset.typing = 'true'
  p.setAttribute('aria-busy','true')
  signal?.addEventListener('abort', stop, {once:true})
  return {
    append(delta) {
      text += delta
      if (timer === undefined) timer = setTimeout(tick, 23)
    },
    finish(value) {
      closed = true
      if (typeof value === 'string') text = value
      if (timer === undefined) tick()
      return finished
    },
    stop
  }
}
