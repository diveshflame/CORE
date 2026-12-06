import { type ReactNode, type RefObject, useEffect, useRef } from 'react'

export type OverlayCloseReason = 'escape' | 'backdrop' | 'button'

interface OverlayDialogProps {
  open: boolean
  variant: 'modal' | 'drawer' | 'popover'
  titleId: string
  onRequestClose: (reason: OverlayCloseReason) => void
  initialFocusRef?: RefObject<HTMLElement | null>
  children: ReactNode
}

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'

export function OverlayDialog({
  open,
  variant,
  titleId,
  onRequestClose,
  initialFocusRef,
  children,
}: OverlayDialogProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const triggerRef = useRef<HTMLElement | null>(null)
  const onCloseRef = useRef(onRequestClose)

  useEffect(() => {
    onCloseRef.current = onRequestClose
  }, [onRequestClose])

  useEffect(() => {
    if (!open) {
      return undefined
    }
    triggerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null

    const focusTarget =
      initialFocusRef?.current ??
      containerRef.current?.querySelector<HTMLElement>(FOCUSABLE_SELECTOR) ??
      containerRef.current
    focusTarget?.focus()

    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.preventDefault()
        e.stopPropagation()
        onCloseRef.current('escape')
        return
      }
      if (e.key !== 'Tab' || !containerRef.current) {
        return
      }
      const focusables = Array.from(
        containerRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
      )
      if (focusables.length === 0) {
        e.preventDefault()
        containerRef.current.focus()
        return
      }
      const first = focusables[0]
      const last = focusables[focusables.length - 1]
      if (e.shiftKey) {
        if (document.activeElement === first || !containerRef.current.contains(document.activeElement)) {
          e.preventDefault()
          last.focus()
        }
      } else if (
        document.activeElement === last ||
        !containerRef.current.contains(document.activeElement)
      ) {
        e.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', handleKeyDown, true)
    return () => {
      document.removeEventListener('keydown', handleKeyDown, true)
      if (triggerRef.current && triggerRef.current.isConnected) {
        triggerRef.current.focus()
      }
    }
  }, [open, initialFocusRef])

  if (!open) {
    return null
  }

  return (
    <div
      className={`overlay-backdrop overlay-backdrop-${variant}`}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) {
          onRequestClose('backdrop')
        }
      }}
    >
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className={`overlay-surface overlay-${variant}`}
      >
        {children}
      </div>
    </div>
  )
}
