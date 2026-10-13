import { createContext, useContext } from 'react'

import type { HrUser } from '../api/hr'

export const HrUserContext = createContext<HrUser | null>(null)

/** The signed-in HR user (provided by HrShell for every /hr page). */
export function useHrUser(): HrUser | null {
  return useContext(HrUserContext)
}
