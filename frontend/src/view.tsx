import { createContext, useContext } from 'react'
import type { Me } from './api'

export interface View {
  me: Me
  space: string // id or "all"
  setSpace: (s: string) => void
  month: string
  setMonth: (m: string) => void
  startSync: (connectionId: number) => void
  showJob: (jobId: string) => void
}
export const ViewContext = createContext<View>(null as unknown as View)
export const useView = () => useContext(ViewContext)
