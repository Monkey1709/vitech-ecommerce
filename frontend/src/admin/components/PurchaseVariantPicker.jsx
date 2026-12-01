import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

const fold = value => String(value ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/gi, 'd').toLowerCase().trim()

export default function PurchaseVariantPicker({ label, options, value, onChange, disabled, className }) {
  const id = useId(), root = useRef(null), input = useRef(null), panel = useRef(null)
  const [open, setOpen] = useState(false), [query, setQuery] = useState(null)
  const [active, setActive] = useState(null), [position, setPosition] = useState(null)
  const selected = options.find(option => option.value === value)
  const terms = fold(query).split(/\s+/).filter(Boolean)
  const filtered = options.filter(option => terms.every(term => fold(option.label).includes(term)))
  const enabled = filtered.filter(option => !option.disabled)
  const current = enabled.find(option => option.value === active) ?? enabled[0]
  const currentId = current?.value
  const visible = open && !disabled

  const close = useCallback(() => {
    setOpen(false)
    if (value) setQuery(null)
  }, [value])
  function choose(option) {
    if (!option || option.disabled || disabled) return
    onChange(option.value, option.label)
    setQuery(null); setOpen(false)
    input.current?.focus()
  }
  function type(text) {
    setQuery(text); setOpen(true); setActive(null)
    const exact = options.filter(option => !option.disabled && [option.label, option.sku, option.name].some(candidate => candidate && fold(candidate) === fold(text)))
    onChange(exact.length === 1 ? exact[0].value : '', text)
  }
  function keyDown(event) {
    if (event.nativeEvent.isComposing) return
    if (event.key === 'Escape' && visible) { event.preventDefault(); event.stopPropagation(); close(); return }
    if (event.key === 'Enter' && visible) { event.preventDefault(); choose(current); return }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault(); setOpen(true)
      const index = enabled.findIndex(option => option.value === current?.value)
      const next = !visible ? (event.key === 'ArrowUp' ? enabled.length - 1 : 0)
        : Math.max(0, Math.min(enabled.length - 1, index + (event.key === 'ArrowDown' ? 1 : -1)))
      setActive(enabled[next]?.value ?? null)
    }
  }

  useLayoutEffect(() => {
    if (!visible) return undefined
    const place = event => {
      if (event?.target instanceof Node && panel.current?.contains(event.target)) return
      const rect = root.current.getBoundingClientRect()
      const below = window.innerHeight - rect.bottom - 12, above = rect.top - 12
      const upwards = below < 180 && above > below
      const maxHeight = Math.max(60, Math.min(240, upwards ? above : below))
      const width = Math.min(rect.width, window.innerWidth - 16)
      setPosition({ left: Math.max(8, Math.min(rect.left, window.innerWidth - width - 8)),
        top: upwards ? undefined : rect.bottom + 4, bottom: upwards ? window.innerHeight - rect.top + 4 : undefined, width, maxHeight })
    }
    place()
    window.addEventListener('resize', place)
    document.addEventListener('scroll', place, true)
    return () => { window.removeEventListener('resize', place); document.removeEventListener('scroll', place, true) }
  }, [visible])
  useEffect(() => {
    if (!visible) return undefined
    const outside = event => { if (!root.current?.contains(event.target) && !panel.current?.contains(event.target)) close() }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [visible, close])
  useEffect(() => {
    if (visible && currentId) document.getElementById(id + '-' + currentId)?.scrollIntoView?.({ block: 'nearest' })
  }, [visible, currentId, id])

  return <div ref={root} className="relative min-w-0" onBlur={event => {
    if (!root.current.contains(event.relatedTarget) && !panel.current?.contains(event.relatedTarget)) close()
  }}>
    <input ref={input} type="text" role="combobox" aria-label={label} aria-autocomplete="list" aria-haspopup="listbox"
      aria-expanded={visible} aria-controls={visible ? id : undefined} aria-activedescendant={visible && current ? id + '-' + current.value : undefined}
      autoComplete="off" placeholder="Gõ tên hoặc SKU để tìm" disabled={disabled} className={className + ' pr-8'}
      value={query ?? selected?.label ?? ''} onChange={event => type(event.target.value)} onKeyDown={keyDown}
      onClick={() => { setOpen(true); setActive(value) }} />
    <button type="button" tabIndex={-1} disabled={disabled} aria-label={'Mở danh sách ' + label.toLowerCase()}
      className="absolute inset-y-0 right-0 flex w-8 cursor-pointer items-center justify-center rounded-r-md text-admin-muted hover:bg-admin-page disabled:cursor-default disabled:opacity-60"
      onMouseDown={event => event.preventDefault()} onClick={() => {
        if (visible) close()
        else { input.current?.focus(); onChange(value, selected?.label ?? ''); setQuery(null); setActive(value); setOpen(true) }
      }}><svg aria-hidden="true" width="12" height="12" viewBox="0 0 16 16" fill="none"><path d="m4 6 4 4 4-4" stroke="currentColor" strokeWidth="1.5" /></svg></button>
    {visible && position && createPortal(<div ref={panel} id={id} role="listbox" aria-label={label}
      style={position} className="fixed z-[100] overflow-y-auto rounded-lg border border-admin-border bg-white p-1 font-admin text-xs text-admin-text shadow-lg">
      {filtered.length ? filtered.map(option => <button type="button" role="option" key={option.value} id={id + '-' + option.value}
        tabIndex={-1} aria-selected={value === option.value} aria-disabled={option.disabled || undefined} disabled={option.disabled}
        className={'block w-full cursor-pointer rounded px-3 py-2 text-left break-words disabled:cursor-not-allowed disabled:opacity-40 ' + (current?.value === option.value ? 'bg-admin-blue text-white' : 'hover:bg-admin-page')}
        onMouseDown={event => event.preventDefault()} onPointerMove={() => { if (!option.disabled) setActive(option.value) }}
        onClick={() => choose(option)}>{option.label}</button>)
        : <p role="status" className="m-0 px-3 py-2 text-admin-muted">Không tìm thấy sản phẩm phù hợp.</p>}
    </div>, document.body)}
  </div>
}
