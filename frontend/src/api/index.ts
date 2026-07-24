import type { Api } from './types'
import { client } from './client'
import { mock } from './mock'

// VITE_MOCK=1 swaps in the in-memory mock adapter — every consumer imports
// `api` from here and never knows which one it's talking to.
export const api: Api = import.meta.env.VITE_MOCK === '1' ? mock : client

export * from './types'
