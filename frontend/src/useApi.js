import { useCallback, useEffect, useRef, useState } from 'react'

/**
 * Load data from an API call when the component mounts (or `deps` change).
 *
 * Returns { data, loading, error, reload }.
 * - On reload, the previous data is kept so the screen does not flash empty.
 * - If two requests overlap, only the newest response is applied.
 */
export function useApi(loader, deps = []) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const requestId = useRef(0)

  // Keep the same loader until `deps` change (same idea as useEffect deps),
  // so the effect below only re-fetches when the inputs really change.
  const load = useCallback(loader, deps)

  const reload = useCallback(async () => {
    const id = ++requestId.current
    setLoading(true)
    setError(null)
    try {
      const result = await load()
      if (id === requestId.current) setData(result)
    } catch (err) {
      if (id === requestId.current) setError(err)
    } finally {
      if (id === requestId.current) setLoading(false)
    }
  }, [load])

  useEffect(() => {
    reload()
  }, [reload])

  return { data, loading, error, reload }
}
