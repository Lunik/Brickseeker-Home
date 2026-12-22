import { useEffect, useLayoutEffect } from 'react'
import { NavigationType, useLocation, useNavigationType } from 'react-router-dom'

// Keyed by history entry, not pathname: `SetDetailPage`'s prev/next pager replaces the URL for
// every set it shows, so a per-pathname key would conflate scroll positions across looking at
// set A vs set B under the same route pattern.
const positions = new Map<string, number>()

/** What scrolls: `#root` on a phone, the document on a desktop (see index.css). */
function scroller(): Element {
  const root = document.getElementById('root')
  return root && getComputedStyle(root).overflowY === 'auto' ? root : document.documentElement
}

/**
 * Resets scroll to the top on every forward navigation (push, and replace too — the pager's
 * paging is a replace, and each set it lands on is different content that should also start at
 * the top), but restores it on a browser-back pop. Same spirit as the persisted filter state
 * already documented in AGENTS.md: losing your place in a list every time you back out of a set
 * is exactly the "insupportable à l'usage" case that rule exists to avoid.
 *
 * `<BrowserRouter>` in its classic (non-data-router) mode has no built-in equivalent of
 * `<ScrollRestoration>`, and the app has one shared scroller rather than a per-screen
 * scroll container, so there is nothing else already doing this.
 */
export function useScrollRestoration() {
  const location = useLocation()
  const navigationType = useNavigationType()

  useEffect(() => {
    // Tracked continuously while this entry is the active one, not saved once on the way out —
    // by the time a route change's own cleanup would run, the new page has already committed and
    // the scroll offset no longer reflects the page being left.
    const save = (event: Event) => {
      const target = scroller()
      // Capturing also catches a sheet's or a carousel's own scrolling, which isn't the page's.
      if (event.target === target || event.target === document) positions.set(location.key, target.scrollTop)
    }
    // An element's `scroll` event doesn't bubble, hence `capture`.
    window.addEventListener('scroll', save, { passive: true, capture: true })
    return () => window.removeEventListener('scroll', save, { capture: true })
  }, [location.key])

  useLayoutEffect(() => {
    scroller().scrollTop = navigationType === NavigationType.Pop ? (positions.get(location.key) ?? 0) : 0
  }, [location.key, navigationType])
}
