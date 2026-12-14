import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type WheelEvent } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useLocation, useParams } from 'react-router-dom'

import { api } from '../api/client'
import type { CaptchaSessionStatus, InteractivePriceRefresh } from '../api/types'
import { ErrorLabel, Spinner } from '../components/ui'

const FRAME_INTERVAL_MS = 120
// ~60 Hz: the remote page sees the real trajectory of the pointer, not a handful of jumps.
const POINTER_MOVE_INTERVAL_MS = 16
// Moves piling up behind a slow request are stale by the time they would land; clicks never drop.
const MAX_PENDING_MOVES = 3

/** Leaves the validation page: closes the window it was opened in, or goes back where it came from. */
function leavePage(returnTo: string) {
  if (window.opener) window.close()
  else window.location.replace(returnTo)
}

export default function CaptchaPage() {
  const { challengeId = 'waiting' } = useParams()
  const location = useLocation()
  const waiting = challengeId === 'waiting'
  const search = new URLSearchParams(location.search)
  const waitingOperationId = search.get('operationId')
  const returnTo = search.get('returnTo') || '/'
  const [frameVersion, setFrameVersion] = useState(0)
  const [interactionError, setInteractionError] = useState<string | null>(null)
  const [waitingError, setWaitingError] = useState<string | null>(null)
  const [submitted, setSubmitted] = useState(false)
  const [operationState, setOperationState] = useState<InteractivePriceRefresh | null>(null)
  const [knownOperationId, setKnownOperationId] = useState<string | null>(waitingOperationId)
  const pointerDown = useRef(false)
  const lastPointerMove = useRef(0)
  const frameTimer = useRef<number | null>(null)
  const cancelOnExit = useRef(true)
  // Input must reach the page in the order it happened: independent requests can overtake each
  // other (an `up` before its `down`), so every event goes through one chain.
  const inputQueue = useRef<Promise<unknown>>(Promise.resolve())
  const pendingMoves = useRef(0)

  const challenge = useQuery({
    queryKey: ['captcha-session', challengeId],
    queryFn: () => api.get<CaptchaSessionStatus>(`/prices/captcha/${encodeURIComponent(challengeId)}`),
    enabled: !waiting,
    retry: 2,
    refetchInterval: submitted ? 1000 : false,
  })

  useEffect(() => {
    if (challenge.data?.operationId) setKnownOperationId(challenge.data.operationId)
  }, [challenge.data?.operationId])

  const operationId = knownOperationId ?? waitingOperationId

  useEffect(() => {
    return () => {
      if (frameTimer.current !== null) window.clearTimeout(frameTimer.current)
    }
  }, [])

  useEffect(() => {
    if (!operationId) return
    const cancel = () => {
      if (cancelOnExit.current) {
        api.cancelOnPageExit(`/prices/interactive/${encodeURIComponent(operationId)}/cancel`)
      }
    }
    window.addEventListener('pagehide', cancel)
    return () => window.removeEventListener('pagehide', cancel)
  }, [operationId])

  function scheduleNextFrame(delay = FRAME_INTERVAL_MS) {
    if (submitted) return
    if (frameTimer.current !== null) window.clearTimeout(frameTimer.current)
    frameTimer.current = window.setTimeout(() => {
      frameTimer.current = null
      setFrameVersion((value) => value + 1)
    }, delay)
  }

  useEffect(() => {
    if (!operationId) return
    let active = true
    async function poll() {
      try {
        const state = await api.get<InteractivePriceRefresh>(
          `/prices/interactive/${encodeURIComponent(operationId ?? '')}`,
        )
        if (!active) return
        setOperationState(state)
        const nextChallenge = state.challenge?.challengeId
        if (nextChallenge && nextChallenge !== challengeId) {
          cancelOnExit.current = false
          window.location.replace(
            `/captcha/${encodeURIComponent(nextChallenge)}?returnTo=${encodeURIComponent(returnTo)}`,
          )
          return
        }
        if (state.status === 'completed' || state.status === 'cancelled') {
          cancelOnExit.current = false
          // A warning is the only place the user learns *why* a source stayed blocked (a retailer
          // serving no slider, say). Leaving at once would drop them on the home page with no
          // explanation, so the page stays and offers the way out itself.
          if (state.status === 'completed' && state.warning) return
          leavePage(returnTo)
        } else if (state.status === 'failed') {
          setWaitingError(state.error ?? 'Actualisation interactive impossible.')
        }
      } catch (caught) {
        if (active) {
          setWaitingError(caught instanceof Error ? caught.message : 'Actualisation introuvable')
        }
      }
    }
    void poll()
    const timer = window.setInterval(() => void poll(), 800)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [challengeId, operationId, returnTo])

  const continueChallenge = useMutation({
    mutationFn: () => api.post(`/prices/captcha/${encodeURIComponent(challengeId)}/continue`),
    onSuccess: () => setSubmitted(true),
  })

  const skipChallenge = useMutation({
    mutationFn: () => api.post(`/prices/captcha/${encodeURIComponent(challengeId)}/skip`),
    onSuccess: () => setSubmitted(true),
  })

  function remoteCoordinates(event: PointerEvent<HTMLDivElement>) {
    const image = event.currentTarget.querySelector('img')
    const rect = event.currentTarget.getBoundingClientRect()
    const width = image?.naturalWidth || 1280
    const height = image?.naturalHeight || 800
    return {
      x: ((event.clientX - rect.left) / rect.width) * width,
      y: ((event.clientY - rect.top) / rect.height) * height,
    }
  }

  function sendInput(path: string, body: object, isMove = false) {
    if (isMove) {
      if (pendingMoves.current >= MAX_PENDING_MOVES) return
      pendingMoves.current += 1
    }
    inputQueue.current = inputQueue.current
      .then(() => api.post(`/prices/captcha/${encodeURIComponent(challengeId)}/${path}`, body))
      .catch((error: Error) => setInteractionError(error.message))
      .finally(() => {
        if (isMove) pendingMoves.current -= 1
      })
  }

  function sendPointer(event: PointerEvent<HTMLDivElement>, eventType: 'move' | 'down' | 'up') {
    const now = performance.now()
    if (eventType === 'move' && now - lastPointerMove.current < POINTER_MOVE_INTERVAL_MS) return
    if (eventType === 'move') lastPointerMove.current = now
    sendInput(
      'pointer',
      {
        eventType,
        ...remoteCoordinates(event),
        button: event.button === 1 ? 'middle' : event.button === 2 ? 'right' : 'left',
      },
      eventType === 'move',
    )
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    pointerDown.current = true
    event.currentTarget.focus()
    event.currentTarget.setPointerCapture(event.pointerId)
    sendPointer(event, 'down')
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    // Hover included: the page must see the pointer arrive, not appear on the target.
    sendPointer(event, 'move')
  }

  function onPointerUp(event: PointerEvent<HTMLDivElement>) {
    if (!pointerDown.current) return
    pointerDown.current = false
    sendPointer(event, 'up')
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId)
    }
  }

  function onWheel(event: WheelEvent<HTMLDivElement>) {
    event.preventDefault()
    sendInput('wheel', { deltaX: event.deltaX, deltaY: event.deltaY })
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.metaKey || event.ctrlKey || event.altKey) return
    const printable = event.key.length === 1 && event.key !== ' '
    const key = event.key === ' ' ? 'Space' : event.key
    event.preventDefault()
    sendInput('key', { key: printable ? null : key, text: printable ? event.key : null })
  }

  const terminal = operationState?.status === 'completed' || operationState?.status === 'cancelled'
  const warning = terminal ? operationState?.warning : null

  if (waiting && !terminal) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-surface px-6 text-center">
        <div className="space-y-3">
          <Spinner className="mx-auto h-7 w-7" />
          <h1 className="text-xl font-bold text-ink">Recherche des prix</h1>
          <p className="text-sm text-ink-muted">
            Cette fenêtre se fermera automatiquement si aucun CAPTCHA n'est demandé.
          </p>
          {waitingError && <ErrorLabel message={waitingError} />}
        </div>
      </div>
    )
  }

  if (operationState?.status === 'failed') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-surface px-6">
        <div className="space-y-4">
          <ErrorLabel message={operationState.error ?? 'Actualisation interactive impossible.'} />
          <button type="button" className="btn-secondary w-full" onClick={() => window.location.replace(returnTo)}>
            Retour à la fiche
          </button>
        </div>
      </div>
    )
  }

  if (submitted || terminal) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-surface px-6 text-center">
        <div className="space-y-3">
          {!terminal && <Spinner className="mx-auto h-7 w-7" />}
          <h1 className="text-xl font-bold text-ink">
            {terminal ? 'Actualisation terminée' : 'Validation en cours…'}
          </h1>
          {warning ? (
            <>
              <p className="whitespace-pre-line text-sm text-ink">{warning}</p>
              <button type="button" className="btn-secondary w-full" onClick={() => leavePage(returnTo)}>
                {window.opener ? 'Fermer' : 'Retour'}
              </button>
            </>
          ) : (
            <p className="text-sm text-ink-muted">
              BrickSeeker vérifie la session et reprend uniquement la source concernée.
            </p>
          )}
        </div>
      </div>
    )
  }

  if (challenge.isError) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-surface px-6">
        <ErrorLabel message="Cette session CAPTCHA est terminée ou a expiré." />
      </div>
    )
  }

  return (
    <div className="flex min-h-screen flex-col bg-surface">
      <header className="sticky top-0 z-10 border-b border-line bg-surface px-4 py-3">
        <h1 className="font-bold text-ink">
          CAPTCHA {challenge.data ? `· ${challenge.data.sourceName}` : ''}
        </h1>
        <p className="text-xs text-ink-muted">
          Interagissez avec la page distante puis confirmez. Les cookies restent chiffrés sur le serveur.
        </p>
      </header>

      <div className="flex flex-1 items-center justify-center overflow-hidden bg-black p-2">
        {challenge.isLoading ? (
          <Spinner className="h-7 w-7 text-white" />
        ) : (
          <div
            className="relative w-full max-w-[1280px] cursor-default overflow-hidden outline-none"
            style={{ aspectRatio: '16 / 10', touchAction: 'none' }}
            tabIndex={0}
            role="application"
            aria-label="Page distante du CAPTCHA"
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
            onWheel={onWheel}
            onKeyDown={onKeyDown}
            onContextMenu={(event) => event.preventDefault()}
          >
            <img
              src={`/api/prices/captcha/${encodeURIComponent(challengeId)}/frame?v=${frameVersion}`}
              alt={`Page ${challenge.data?.sourceName ?? 'retailer'} à valider`}
              className="h-full w-full select-none object-contain"
              draggable={false}
              onLoad={() => scheduleNextFrame()}
              onError={() => scheduleNextFrame(1000)}
            />
          </div>
        )}
      </div>

      <footer className="sticky bottom-0 grid gap-2 border-t border-line bg-surface p-3 sm:grid-cols-2">
        {(interactionError || continueChallenge.isError || skipChallenge.isError) && (
          <ErrorLabel
            message={
              interactionError
              ?? ((continueChallenge.error ?? skipChallenge.error) as Error).message
            }
            className="sm:col-span-2"
          />
        )}
        <button
          type="button"
          className="btn-primary w-full"
          onClick={() => continueChallenge.mutate()}
          disabled={continueChallenge.isPending || skipChallenge.isPending}
        >
          J'ai terminé
        </button>
        <button
          type="button"
          className="btn-secondary w-full"
          onClick={() => skipChallenge.mutate()}
          disabled={continueChallenge.isPending || skipChallenge.isPending}
        >
          Ignorer cette source
        </button>
      </footer>
    </div>
  )
}
