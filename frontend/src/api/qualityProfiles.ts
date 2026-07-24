import type { QualityProfilesResponse } from './types'

// Hardcoded fallback only — used if GET /api/meta/quality-profiles is
// unreachable (e.g. mock mode before the endpoint responds, or a transient
// network error). The server's config/models.yml is always the source of
// truth; this exists purely so the slider still renders sensible labels
// without a network round trip. Keep this in sync by hand with
// config/models.yml's quality_speed_profiles + default_profile:
//
//   "1": Turbo    "2": Fast    "3": Balanced    "4": Quality (default)   "5": Max
export const FALLBACK_QUALITY_PROFILES: QualityProfilesResponse = {
  levels: [
    { level: '1', label: 'Turbo' },
    { level: '2', label: 'Fast' },
    { level: '3', label: 'Balanced' },
    { level: '4', label: 'Quality' },
    { level: '5', label: 'Max' },
  ],
  default_level: '4',
}
