import type { EvidenceMetadata } from '../types/api'
import { apiClient } from './apiClient'

export const evidenceService = {
  async getEvidenceMetadata(evidenceId: string): Promise<EvidenceMetadata> {
    const { data } = await apiClient.get<EvidenceMetadata>(
      `/api/v1/evidence/${encodeURIComponent(evidenceId)}`,
    )
    return data
  },

  async deleteEvidence(evidenceId: string): Promise<void> {
    await apiClient.delete(`/api/v1/evidence/${encodeURIComponent(evidenceId)}`)
  },
}
