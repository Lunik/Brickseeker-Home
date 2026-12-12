import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from '../api/client'
import type { CredentialCheck } from '../api/types'
import SecretField from './SecretField'
import { Badge, ConfirmDialog, ErrorLabel, Sheet, Spinner } from './ui'

const CHECK_KEY = ['bricklink-credentials-check']

/** One real signed call to BrickLink — "enregistré" does not mean "accepté". */
export function useBrickLinkCheck(configured: boolean) {
  return useQuery({
    queryKey: [...CHECK_KEY, configured],
    queryFn: () => api.post<CredentialCheck>('/settings/credentials/bricklink/verify'),
    enabled: configured,
    staleTime: 5 * 60_000,
    retry: false,
  })
}

export function BrickLinkStatusBadge({ configured }: { configured: boolean }) {
  const check = useBrickLinkCheck(configured)
  if (!configured) return <Badge tone="neutral">Non configuré</Badge>
  if (check.isPending) return <Badge tone="neutral">Vérification…</Badge>
  switch (check.data?.status) {
    case 'valid':
      return <Badge tone="positive">Identifiants valides</Badge>
    case 'invalid':
      return <Badge tone="negative">Identifiants refusés</Badge>
    case 'unconfigured':
      return <Badge tone="neutral">Non configuré</Badge>
    default:
      return <Badge tone="warning">Vérification impossible</Badge>
  }
}

const EMPTY = { consumerKey: '', consumerSecret: '', token: '', tokenSecret: '' }

export function BrickLinkConfigSheet({
  open,
  configured,
  onClose,
  onChanged,
}: {
  open: boolean
  configured: boolean
  onClose: () => void
  /** Called after credentials were saved or deleted, so the settings payload is refetched. */
  onChanged: () => Promise<void>
}) {
  const queryClient = useQueryClient()
  const [values, setValues] = useState(EMPTY)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const check = useBrickLinkCheck(configured)

  async function perform(action: () => Promise<unknown>) {
    setBusy(true)
    setError(null)
    try {
      await action()
      await onChanged()
      await queryClient.invalidateQueries({ queryKey: CHECK_KEY })
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Action impossible')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Sheet open={open} title="BrickLink" onClose={onClose}>
      <div className="space-y-3">
        <div className="flex items-center gap-2">
          <BrickLinkStatusBadge configured={configured} />
          {configured && (
            <button
              type="button"
              className="btn-ghost px-2 py-0.5 text-xs"
              disabled={check.isFetching}
              onClick={() => void queryClient.invalidateQueries({ queryKey: CHECK_KEY })}
            >
              {check.isFetching ? <Spinner className="h-3.5 w-3.5" /> : 'Tester à nouveau'}
            </button>
          )}
        </div>
        {check.data?.message && check.data.status !== 'valid' && (
          <p className="text-xs text-ink-faint">{check.data.message}</p>
        )}
        <p className="text-xs text-ink-faint">
          Générez les 4 valeurs OAuth sur{' '}
          <a className="underline" href="https://www.bricklink.com/v3/api.page" target="_blank" rel="noreferrer noopener">
            bricklink.com/v3/api.page
          </a>
          . Sans elles, les lignes BrickLink (neuf et occasion) sont simplement omises.
        </p>
        <SecretField label="Consumer Key" value={values.consumerKey} onChange={(v) => setValues({ ...values, consumerKey: v })} />
        <SecretField label="Consumer Secret" value={values.consumerSecret} onChange={(v) => setValues({ ...values, consumerSecret: v })} />
        <SecretField label="Token" value={values.token} onChange={(v) => setValues({ ...values, token: v })} />
        <SecretField label="Token Secret" value={values.tokenSecret} onChange={(v) => setValues({ ...values, tokenSecret: v })} />
        {error && <ErrorLabel message={error} className="text-xs" />}
        <div className="flex gap-2">
          <button
            type="button"
            className="btn-primary flex-1"
            disabled={busy || !Object.values(values).every(Boolean)}
            onClick={() =>
              void perform(async () => {
                await api.put('/settings/credentials/bricklink', values)
                setValues(EMPTY)
              })
            }
          >
            Enregistrer
          </button>
          {configured && (
            <button type="button" className="btn-secondary" disabled={busy} onClick={() => setConfirmDelete(true)}>
              Supprimer
            </button>
          )}
        </div>
      </div>
      <ConfirmDialog
        open={confirmDelete}
        title="Supprimer les identifiants BrickLink ?"
        message="Les prix BrickLink ne seront plus récupérés tant qu'ils ne sont pas ressaisis."
        confirmLabel="Supprimer"
        destructive
        onConfirm={() => {
          setConfirmDelete(false)
          void perform(() => api.delete('/settings/credentials/bricklink'))
        }}
        onCancel={() => setConfirmDelete(false)}
      />
    </Sheet>
  )
}
