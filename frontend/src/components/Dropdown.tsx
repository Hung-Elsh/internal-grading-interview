import { useEffect, useRef, type ReactNode } from 'react'

/** Small popover built on <details>: closes on outside click and on Escape. */
export function Dropdown({ label, children }: { label: ReactNode; children: ReactNode }) {
  const ref = useRef<HTMLDetailsElement>(null)

  useEffect(() => {
    function close(event: MouseEvent | KeyboardEvent) {
      const element = ref.current
      if (!element?.open) return
      const outside = event instanceof MouseEvent && !element.contains(event.target as Node)
      const escape = event instanceof KeyboardEvent && event.key === 'Escape'
      if (outside || escape) element.open = false
    }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', close)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', close)
    }
  }, [])

  return (
    <details ref={ref} className="dropdown">
      <summary className="dropdown-toggle">{label} ▾</summary>
      <div className="dropdown-panel">{children}</div>
    </details>
  )
}
