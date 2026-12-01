import { useEffect, useRef, useState } from 'react'

/** A screenshot in a browser frame, with the page URL on top. Click it to see it full size. */
export function Screen({ src, url, alt }: { src: string | null; url: string; alt: string }) {
  const [failed, setFailed] = useState<string | null>(null)
  const [big, setBig] = useState(false)
  const shown = src && failed !== src
  return (
    <div className="border-2 border-ink bg-card">
      <div className="flex items-center gap-3 border-b border-rule bg-paper-2 px-3 py-1.5">
        <span className="min-w-0 flex-1 truncate font-mono text-xs text-ink-2">{url || ' '}</span>
        {shown ? (
          <button type="button" onClick={() => setBig(true)}
                  className="shrink-0 border border-ink bg-card px-2 py-0.5 text-xs font-semibold text-ink hover:bg-paper">
            Enlarge
          </button>
        ) : null}
      </div>
      {shown ? (
        <button type="button" onClick={() => setBig(true)} aria-label={`Enlarge: ${alt}`}
                className="block w-full cursor-zoom-in border-0 bg-transparent p-0">
          <img src={src} alt={alt} onError={() => setFailed(src)} className="block h-auto w-full" />
        </button>
      ) : (
        <div className="flex min-h-[220px] items-center px-6 py-10 text-sm text-ink-3">
          {src ? "This screenshot couldn't be loaded." : "The judge wasn't shown this screen. Steps with a dot on the replay below have one."}
        </div>
      )}
      {big && src ? <Lightbox src={src} url={url} alt={alt} onClose={() => setBig(false)} /> : null}
    </div>
  )
}

/** The screenshot at full size over the page. Esc, a click outside the image, or Close dismisses it. */
function Lightbox({ src, url, alt, onClose }: { src: string; url: string; alt: string; onClose: () => void }) {
  const close = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null
    close.current?.focus()
    const on = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
      e.stopPropagation()  // the review page's F / S / arrow keys stay off while the screenshot is open
    }
    window.addEventListener('keydown', on, true)
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      window.removeEventListener('keydown', on, true)
      document.body.style.overflow = overflow
      prev?.focus()
    }
  }, [onClose])
  return (
    <div role="dialog" aria-modal="true" aria-label={`Screenshot: ${alt}`} onClick={onClose}
         className="fixed inset-0 z-50 flex flex-col bg-ink/90 p-3 sm:p-6">
      <div className="mx-auto flex w-full max-w-[1600px] items-center gap-3 pb-3 text-paper" onClick={(e) => e.stopPropagation()}>
        <span className="min-w-0 flex-1 truncate font-mono text-sm">{url}</span>
        <button ref={close} type="button" onClick={onClose}
                className="min-h-10 shrink-0 border-2 border-paper bg-transparent px-4 font-semibold text-paper hover:bg-paper hover:text-ink">
          Close <kbd className="ml-1 font-mono text-xs opacity-70">Esc</kbd>
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-auto">
        <img src={src} alt={alt} onClick={(e) => e.stopPropagation()}
             className="mx-auto block h-auto max-w-none border-2 border-paper bg-card sm:max-w-full" />
      </div>
    </div>
  )
}
