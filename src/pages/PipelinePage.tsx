import { useState } from 'react'
import { DndContext, DragOverlay, useDraggable, useDroppable } from '@dnd-kit/core'
import type { DragEndEvent } from '@dnd-kit/core'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { PIPELINE_STAGES as stages, titleCase, type ApiApplicationStatus, type Stage, type UiPipelineApplication } from '../types/ats'
import { PageHeader } from './RecruiterPages'
import { useRole } from '../app/RoleContext'
import { EmptyState, ErrorState, LoadingState } from '../components/AsyncStates'
import { apiErrorMessage } from '../services/apiClient'
import { atsService } from '../services/atsService'

interface PendingMove {
  applicationId: string
  stage: ApiApplicationStatus
}

const managedStages: ApiApplicationStatus[] = ['screening', 'interview', 'offer', 'hired', 'rejected']

export function PipelinePage() {
  const [filter, setFilter] = useState('All jobs')
  const [activeId, setActiveId] = useState<string | null>(null)
  const [pendingMove, setPendingMove] = useState<PendingMove | null>(null)
  const [rejectionReason, setRejectionReason] = useState('')
  const [error, setError] = useState('')
  const queryClient = useQueryClient()
  const { role } = useRole()
  const canManage = role === 'admin' || role === 'recruiter'
  const pipelineQuery = useQuery({
    queryKey: ['pipeline-applications'],
    queryFn: () => atsService.getPipelineApplications(canManage),
  })
  const jobsQuery = useQuery({
    queryKey: ['jobs'],
    queryFn: () => atsService.getJobs(),
    enabled: canManage,
  })
  const transitionMutation = useMutation({
    mutationFn: ({ applicationId, stage, reason }: PendingMove & { reason?: string }) =>
      atsService.transitionApplication(applicationId, stage, reason),
    onSuccess: async () => {
      setError('')
      setPendingMove(null)
      setRejectionReason('')
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['pipeline-applications'] }),
        queryClient.invalidateQueries({ queryKey: ['candidates'] }),
        queryClient.invalidateQueries({ queryKey: ['candidate'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      ])
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Application stage could not be updated.')),
  })
  if (pipelineQuery.isLoading || (canManage && jobsQuery.isLoading)) return <LoadingState label="Loading hiring pipeline..." />
  if (pipelineQuery.isError || (canManage && jobsQuery.isError)) {
    return <ErrorState description="The hiring pipeline could not be loaded." onRetry={() => {
      void pipelineQuery.refetch()
      void jobsQuery.refetch()
    }} />
  }
  const items = pipelineQuery.data ?? []
  const visible = items.filter(item => filter === 'All jobs' || item.jobId === filter)
  const active = items.find(item => item.applicationId === activeId)
  const moveTo = (applicationId: string, value: string) => {
    if (!stages.includes(value as Stage)) return
    const stage = value.toLowerCase() as ApiApplicationStatus
    if (!managedStages.includes(stage)) return
    const application = items.find(item => item.applicationId === applicationId)
    if (application?.stage.toLowerCase() === stage) return
    if (stage === 'rejected') {
      setPendingMove({ applicationId, stage })
      setRejectionReason('')
      return
    }
    transitionMutation.mutate({ applicationId, stage })
  }
  const handleDragEnd = ({ active: dragActive, over }: DragEndEvent) => {
    setActiveId(null)
    if (!over) return
    moveTo(String(dragActive.id), String(over.id))
  }

  return (
    <>
      <PageHeader title="Hiring pipeline" subtitle="Move applications through validated stages. Updates are saved to the application record." />
      <div className="toolbar">
        <label>Job
          <select value={filter} onChange={event => setFilter(event.target.value)} disabled={!canManage}>
            <option>All jobs</option>{(jobsQuery.data ?? []).map(job => <option value={job.id} key={job.id}>{job.title}</option>)}
          </select>
        </label>
      </div>
      {error && <div className="inline-error" role="alert">{error}</div>}
      {pendingMove && <section className="panel rejection-prompt" role="dialog" aria-modal="true" aria-labelledby="rejection-title">
        <h2 id="rejection-title">Reject application</h2>
        <p>A rejection reason is required and will be recorded in the stage history.</p>
        <label>Reason<textarea rows={3} value={rejectionReason} onChange={event => setRejectionReason(event.target.value)} required /></label>
        <div className="button-row">
          <button className="primary-button" type="button" disabled={!rejectionReason.trim() || transitionMutation.isPending} onClick={() => transitionMutation.mutate({ ...pendingMove, reason: rejectionReason })}>
            {transitionMutation.isPending ? 'Saving…' : 'Confirm rejection'}
          </button>
          <button className="secondary-button" type="button" onClick={() => setPendingMove(null)}>Cancel</button>
        </div>
      </section>}
      {visible.length === 0
        ? <EmptyState title="No applications yet" description="Applications appear here when candidates apply to an open job." />
        : <DndContext onDragStart={event => setActiveId(String(event.active.id))} onDragEnd={handleDragEnd}>
          <div className="kanban-board">{stages.map(stage => <StageColumn
            key={stage}
            stage={stage}
            applications={visible.filter(item => item.stage === stage)}
            canManage={canManage}
          />)}</div>
          <DragOverlay>{active && <PipelineCard application={active} dragging readOnly={!canManage} />}</DragOverlay>
        </DndContext>}
    </>
  )
}

function StageColumn({ stage, applications, canManage }: { stage: Stage; applications: UiPipelineApplication[]; canManage: boolean }) {
  const { setNodeRef, isOver } = useDroppable({ id: stage })
  return (
    <section ref={setNodeRef} className={isOver ? 'kanban-column over' : 'kanban-column'}>
      <div className="kanban-heading"><h2>{stage}</h2><span>{applications.length}</span></div>
      <div className="kanban-cards">{applications.map(application => (
        <PipelineCard key={application.applicationId} application={application} readOnly={!canManage} />
      ))}</div>
    </section>
  )
}

function PipelineCard({ application, dragging = false, readOnly = false }: { application: UiPipelineApplication; dragging?: boolean; readOnly?: boolean }) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id: application.applicationId,
    disabled: dragging || readOnly,
  })
  const style = !dragging && transform
    ? { transform: `translate3d(${transform.x}px, ${transform.y}px, 0)` }
    : undefined
  return (
    <article
      ref={dragging ? undefined : setNodeRef}
      style={style}
      {...(dragging ? {} : listeners)}
      {...(dragging ? {} : attributes)}
      className={dragging || isDragging ? 'candidate-card dragging' : 'candidate-card'}
    >
      <div className="candidate-card-top"><span className="avatar small">{application.initials}</span></div>
      {readOnly ? <b>{application.name}</b> : <Link to={`/recruiter/candidates/${application.id}`} onClick={event => event.stopPropagation()}><b>{application.name}</b></Link>}
      <p>{application.role}</p>
      <small>{application.location ?? 'Location not specified'} · {application.experience}</small>
      {application.score != null && <small>Match score: {application.score}%</small>}
      <small>Applied {new Date(application.created_at).toLocaleDateString()} · {titleCase(application.stage.toLowerCase())}</small>
    </article>
  )
}
