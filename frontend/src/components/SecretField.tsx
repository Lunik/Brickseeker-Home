import { useState } from 'react'

import Icon from './Icon'

export default function SecretField({
  label,
  value,
  onChange,
  placeholder,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  placeholder?: string
}) {
  const [visible, setVisible] = useState(false)
  return (
    <label className="block space-y-1.5">
      <span className="section-title">{label}</span>
      <span className="flex gap-2">
        <input
          className="input"
          type={visible ? 'text' : 'password'}
          value={value}
          placeholder={placeholder}
          autoComplete="off"
          onChange={(event) => onChange(event.target.value)}
        />
        <button
          type="button"
          className="btn-secondary px-3"
          onClick={() => setVisible((current) => !current)}
          aria-label={visible ? 'Masquer' : 'Afficher'}
        >
          <Icon name={visible ? 'eye-off' : 'eye'} />
        </button>
      </span>
    </label>
  )
}
