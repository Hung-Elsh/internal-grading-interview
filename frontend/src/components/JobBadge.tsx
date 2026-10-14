import { jobStatusLabel, type JobStatus } from '../api/hr'

export function JobBadge({ status }: { status: JobStatus }) {
  const tone = status === 'scored' ? '' : status === 'queued' ? 'pending' : 'failed'
  return <span className={`badge ${tone}`}>{jobStatusLabel(status)}</span>
}
