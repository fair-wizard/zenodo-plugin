import { Icon, Spinner } from '@ds-wizard/plugin-sdk/ui/Icon'
import { VisuallyHidden } from '@ds-wizard/plugin-sdk/ui/Text'
import { KeyboardEvent, useEffect, useId, useRef, useState } from 'react'

import { errorMessage } from '../api'
import ItemSummary, { Summary } from './ItemSummary'

type Props<T> = {
    label: string
    placeholder: string
    value: T | null
    search: (q: string) => Promise<T[]>
    keyOf: (item: T) => string
    view: (item: T) => Summary
    onChange: (item: T | null) => void
    clearable?: boolean
    error?: string
}

// The wizard's typehint input (its combobox markup and behaviour): the chosen
// item in the trigger, and a popup with a search field and the suggestions.
export default function TypeHint<T>(props: Props<T>) {
    const { label, placeholder, value, keyOf, view, onChange, clearable } = props
    const id = `typehint-${useId().replace(/[^a-zA-Z0-9]/g, '')}`
    const [open, setOpen] = useState(false)
    const [query, setQuery] = useState('')
    const [results, setResults] = useState<T[]>([])
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState<string>()
    const [highlighted, setHighlighted] = useState(0)
    const input = useRef<HTMLInputElement>(null)
    const trigger = useRef<HTMLButtonElement>(null)
    const search = useRef(props.search)
    search.current = props.search

    useEffect(() => {
        if (!open) return
        input.current?.focus()
        let cancelled = false
        setLoading(true)
        setError(undefined)
        // Opening asks at once; typing waits for a pause.
        const timer = window.setTimeout(
            () => {
                search
                    .current(query.trim())
                    .then((found) => {
                        if (cancelled) return
                        setResults(found)
                        setHighlighted(0)
                        setLoading(false)
                    })
                    .catch((e) => {
                        if (cancelled) return
                        setResults([])
                        setError(errorMessage(e))
                        setLoading(false)
                    })
            },
            query ? 300 : 0,
        )
        return () => {
            cancelled = true
            window.clearTimeout(timer)
        }
    }, [open, query])

    const close = () => {
        setOpen(false)
        setQuery('')
        setResults([])
    }

    const choose = (item: T) => {
        onChange(item)
        close()
        trigger.current?.focus()
    }

    const onKeyDown = (event: KeyboardEvent) => {
        const count = results.length
        const move = (to: number) => count > 0 && setHighlighted((to + count) % count)
        if (event.key === 'ArrowDown') move(highlighted + 1)
        else if (event.key === 'ArrowUp') move(highlighted - 1)
        else if (event.key === 'Home') move(0)
        else if (event.key === 'End') move(count - 1)
        else if (event.key === 'Escape') {
            close()
            trigger.current?.focus()
        } else if (event.key === 'Enter') {
            if (results[highlighted] !== undefined) choose(results[highlighted])
        } else return
        // Also keeps Enter from sending the form around the field.
        event.preventDefault()
        event.stopPropagation()
    }

    const emptyText = error ?? 'No results matching your search were found.'

    return (
        <div className="ui-field">
            <label className="ui-field__label" id={`${id}-label`} htmlFor={`${id}-trigger`}>
                {label}
            </label>
            <div className="ui-combobox" id={id}>
                <div
                    className={`ui-combobox__trigger-row${clearable && value ? ' is-clearable' : ''}`}
                >
                    <button
                        ref={trigger}
                        type="button"
                        id={`${id}-trigger`}
                        className={['ui-combobox__trigger', open && 'is-open', !value && 'is-empty']
                            .filter(Boolean)
                            .join(' ')}
                        aria-haspopup="listbox"
                        // Named by the label and what is chosen.
                        aria-labelledby={`${id}-label ${id}-trigger`}
                        aria-expanded={open}
                        onClick={() => setOpen(true)}
                    >
                        {value ? (
                            <ItemSummary {...view(value)} />
                        ) : (
                            <span className="ui-combobox__placeholder">{placeholder}</span>
                        )}
                    </button>
                    {clearable && value && (
                        <button
                            type="button"
                            className="ui-combobox__clear"
                            aria-label={`Clear ${label}`}
                            onClick={() => onChange(null)}
                        >
                            <Icon name="fa-xmark" />
                        </button>
                    )}
                </div>
                {open && (
                    <div className="ui-combobox__popup">
                        <div className="ui-combobox__search">
                            <span className="ui-combobox__search-icon">
                                {loading ? <Spinner /> : <Icon name="fa-magnifying-glass" />}
                            </span>
                            <input
                                ref={input}
                                type="text"
                                className="ui-input"
                                value={query}
                                placeholder="Search..."
                                autoComplete="off"
                                role="combobox"
                                aria-label={label}
                                aria-expanded
                                aria-controls={`${id}-listbox`}
                                aria-autocomplete="list"
                                aria-activedescendant={
                                    results.length > 0 ? `${id}-option-${highlighted}` : undefined
                                }
                                onChange={(event) => setQuery(event.target.value)}
                                onKeyDown={onKeyDown}
                                onBlur={close}
                            />
                        </div>
                        <ul
                            className="ui-combobox__listbox"
                            id={`${id}-listbox`}
                            role="listbox"
                            aria-label={label}
                            aria-busy={loading}
                        >
                            {results.map((item, index) => (
                                <li
                                    key={keyOf(item)}
                                    id={`${id}-option-${index}`}
                                    role="option"
                                    aria-selected={index === highlighted}
                                    className={`ui-combobox__option${index === highlighted ? ' is-highlighted' : ''}`}
                                    // The search field keeps the focus.
                                    onMouseDown={(event) => event.preventDefault()}
                                    onMouseEnter={() => setHighlighted(index)}
                                    onClick={() => choose(item)}
                                >
                                    <ItemSummary {...view(item)} />
                                </li>
                            ))}
                        </ul>
                        {!loading && results.length === 0 && (
                            <div className="ui-combobox__empty">{emptyText}</div>
                        )}
                        <VisuallyHidden>
                            <span role="status">{loading ? '' : `${results.length} results`}</span>
                        </VisuallyHidden>
                    </div>
                )}
            </div>
            {props.error && (
                <p className="ui-field__error" role="alert">
                    <span className="ui-field__error-icon" aria-hidden="true">
                        !
                    </span>
                    {props.error}
                </p>
            )}
        </div>
    )
}
