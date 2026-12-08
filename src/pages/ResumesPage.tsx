import { useEffect, useState, type ChangeEvent, type DragEvent } from 'react'
import { ArrowDownToLine, CheckCircle2, FileText, RotateCw, UploadCloud } from 'lucide-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { PageHeader } from './RecruiterPages'
import { EmptyState, ErrorState, LoadingState } from '../components/AsyncStates'
import { apiErrorMessage } from '../services/apiClient'
import { atsService, type ResumeMetadata } from '../services/atsService'

const reviewableFields = [
  ['full_name', 'Full name'],
  ['email', 'Email'],
  ['phone', 'Phone'],
  ['location', 'Location'],
  ['linkedin_url', 'LinkedIn'],
  ['github_url', 'GitHub'],
  ['portfolio_url', 'Portfolio'],
  ['skills', 'Skills'],
  ['education', 'Education'],
  ['experience', 'Experience'],
  ['projects', 'Projects'],
  ['certifications', 'Certifications'],
] as const

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function ResumesPage() {
  const queryClient = useQueryClient()
  const [candidateId, setCandidateId] = useState('')
  const [resumeId, setResumeId] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [selectedFields, setSelectedFields] = useState<string[]>([])
  const [error, setError] = useState('')
  const candidatesQuery = useQuery({ queryKey: ['candidates'], queryFn: () => atsService.getCandidates() })
  const candidates = candidatesQuery.data ?? []
  const selectedCandidate = candidates.find(candidate => candidate.id === candidateId)
  const resumesQuery = useQuery({
    queryKey: ['candidate-resumes', candidateId],
    queryFn: () => atsService.listResumes(candidateId),
    enabled: Boolean(candidateId),
  })
  const resumes = resumesQuery.data ?? []
  const selectedResume = resumes.find(resume => resume.id === resumeId) ?? resumes[0]
  const parseStatusQuery = useQuery({
    queryKey: ['resume-parse-status', selectedResume?.id],
    queryFn: () => atsService.getResumeParsingStatus(selectedResume?.id ?? ''),
    enabled: Boolean(selectedResume),
    refetchInterval: query => {
      const currentStatus = query.state.data?.status
      return currentStatus === 'queued' || currentStatus === 'processing' ? 2500 : false
    },
  })
  const parseResultQuery = useQuery({
    queryKey: ['resume-parse-result', selectedResume?.id],
    queryFn: () => atsService.getResumeParsingResult(selectedResume?.id ?? ''),
    enabled: Boolean(selectedResume && parseStatusQuery.data?.status === 'completed'),
  })

  useEffect(() => {
    if (!candidateId && candidates[0]) setCandidateId(candidates[0].id)
  }, [candidateId, candidates])
  useEffect(() => {
    if (resumes.length && !resumes.some(resume => resume.id === resumeId)) {
      setResumeId(resumes[0].id)
    }
  }, [resumeId, resumes])
  useEffect(() => {
    setSelectedFields([])
  }, [resumeId])

  const refreshResumes = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['candidate-resumes', candidateId] }),
      queryClient.invalidateQueries({ queryKey: ['resume-parse-status', resumeId] }),
      queryClient.invalidateQueries({ queryKey: ['resume-parse-result', resumeId] }),
    ])
  }
  const uploadMutation = useMutation({
    mutationFn: ({ profileId, resumeFile }: { profileId: string; resumeFile: File }) =>
      atsService.uploadResume(profileId, resumeFile),
    onSuccess: async uploaded => {
      setFile(null)
      setResumeId(uploaded.id)
      setError('')
      await queryClient.invalidateQueries({ queryKey: ['candidate-resumes', candidateId] })
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Resume upload failed.')),
  })
  const parseMutation = useMutation({
    mutationFn: atsService.startResumeParsing,
    onSuccess: refreshResumes,
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Resume parsing could not be started.')),
  })
  const retryMutation = useMutation({
    mutationFn: atsService.retryResumeParsing,
    onSuccess: refreshResumes,
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Resume parsing could not be retried.')),
  })
  const approvalMutation = useMutation({
    mutationFn: () => atsService.approveResumeParsing(selectedResume?.id ?? '', selectedFields),
    onSuccess: async () => {
      setError('')
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['candidates'] }),
        queryClient.invalidateQueries({ queryKey: ['candidate', candidateId] }),
        queryClient.invalidateQueries({ queryKey: ['my-candidate-profile'] }),
      ])
    },
    onError: mutationError => setError(apiErrorMessage(mutationError, 'Selected information could not be approved.')),
  })

  const setUploadFile = (fileList: FileList | null) => {
    const selected = fileList?.[0]
    if (selected) {
      setFile(selected)
      setError('')
    }
  }
  const onFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    setUploadFile(event.currentTarget.files)
    event.currentTarget.value = ''
  }
  const onDrop = (event: DragEvent<HTMLLabelElement>) => {
    event.preventDefault()
    setUploadFile(event.dataTransfer.files)
  }
  const download = async (resume: ResumeMetadata) => {
    try {
      saveBlob(await atsService.downloadResume(resume.id), resume.original_filename)
    } catch (downloadError) {
      setError(apiErrorMessage(downloadError, 'Resume download failed.'))
    }
  }
  const toggleReviewField = (field: string) => {
    setSelectedFields(current => current.includes(field)
      ? current.filter(value => value !== field)
      : [...current, field])
  }
  const parsedData = parseResultQuery.data?.extracted_data
  const hasExtractedValue = (field: string) => {
    if (!parsedData) return false
    if (field in parsedData.personal) {
      const value = parsedData.personal[field as keyof typeof parsedData.personal]
      if (field === 'email' && value && selectedCandidate) {
        return value.toLowerCase() === selectedCandidate.email.toLowerCase()
      }
      return Boolean(value)
    }
    if (field === 'skills') return Object.values(parsedData.skills).some(values => values.length > 0)
    if (field === 'education') return parsedData.education.some(item => item.institution)
    if (field === 'experience') return parsedData.experience.some(item => item.company && item.title && item.start_date)
    if (field === 'projects') return parsedData.projects.some(item => item.name)
    if (field === 'certifications') return parsedData.certifications.length > 0
    return false
  }

  if (candidatesQuery.isLoading) return <LoadingState label="Loading candidate profiles..." />
  if (candidatesQuery.isError) {
    return <ErrorState description="Candidate profiles could not be loaded." onRetry={() => candidatesQuery.refetch()} />
  }

  return <>
    <PageHeader title="Resume parsing" subtitle="Upload, parse, and review extracted information before accepting it into a candidate profile." />
    {candidates.length === 0
      ? <EmptyState title="No candidate profiles" description="Create or import a candidate profile before uploading a resume." />
      : <>
        <div className="toolbar"><label>Candidate
          <select value={candidateId} onChange={event => { setCandidateId(event.target.value); setResumeId('') }}>
            {candidates.map(candidate => <option key={candidate.id} value={candidate.id}>{candidate.name} · {candidate.email}</option>)}
          </select>
        </label></div>
        {error && <div className="inline-error" role="alert">{error}</div>}
        <div className="resume-layout">
          <section className="panel">
            <div className="panel-header"><h2>Upload a resume version</h2><span className="muted">{selectedCandidate?.name}</span></div>
            <label className="drop-zone" onDragOver={event => event.preventDefault()} onDrop={onDrop}>
              <input type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={onFileChange} />
              <UploadCloud size={30} /><b>{file ? file.name : 'Drop a resume here or browse'}</b>
              <span>One PDF or DOCX file per upload. The server validates file content and size.</span>
            </label>
            {file && <div className="upload-row"><FileText size={18} /><span>{file.name} · {Math.ceil(file.size / 1024)} KB</span>
              <button className="primary-button" type="button" disabled={uploadMutation.isPending || !candidateId} onClick={() => uploadMutation.mutate({ profileId: candidateId, resumeFile: file })}>
                {uploadMutation.isPending ? 'Uploading…' : 'Upload'}
              </button>
            </div>}
            <h2>Resume versions</h2>
            {resumesQuery.isLoading && <p className="muted">Loading resume metadata…</p>}
            {resumesQuery.isError && <p className="inline-error">Resume versions could not be loaded.</p>}
            {resumes.length === 0 && !resumesQuery.isLoading
              ? <p className="muted">No resumes uploaded for this candidate.</p>
              : resumes.map(resume => <button type="button" className={`upload-row ${resume.id === selectedResume?.id ? 'active-resume-row' : ''}`} key={resume.id} onClick={() => setResumeId(resume.id)}>
                <FileText size={18} /><span><b>{resume.original_filename}</b><small>Version {resume.version_number} · {resume.file_type.toUpperCase()} · {resume.processing_status}</small></span>
                <span>{resume.is_active ? 'Active' : ''}</span>
              </button>)}
          </section>
          <section className="panel">
            <div className="panel-header"><h2>Parsing review</h2>{selectedResume && <button className="ghost-button" type="button" onClick={() => void download(selectedResume)}><ArrowDownToLine size={15} />Download original</button>}</div>
            {!selectedResume
              ? <EmptyState title="Select a resume" description="Upload or select a candidate resume to view processing options." />
              : <>
                <div className="resume-status">
                  <b>Status: {parseStatusQuery.data?.status ?? selectedResume.processing_status}</b>
                  {parseStatusQuery.data?.latest_attempt && <small>Parser {parseStatusQuery.data.latest_attempt.parser_version} · Attempt {parseStatusQuery.data.latest_attempt.attempt_number}</small>}
                  {parseStatusQuery.data?.latest_attempt?.error_code && <small>Processing failed ({parseStatusQuery.data.latest_attempt.error_code}).</small>}
                </div>
                {parseStatusQuery.isError && <p className="inline-error">Parsing status could not be loaded.</p>}
                {parseStatusQuery.data?.status === 'failed'
                  ? <button className="secondary-button" type="button" disabled={retryMutation.isPending} onClick={() => retryMutation.mutate(selectedResume.id)}><RotateCw size={15} />{retryMutation.isPending ? 'Retrying…' : 'Retry parsing'}</button>
                  : parseStatusQuery.data?.status !== 'completed' && <button className="primary-button" type="button" disabled={parseMutation.isPending || ['queued', 'processing'].includes(parseStatusQuery.data?.status ?? '')} onClick={() => parseMutation.mutate(selectedResume.id)}>
                    {parseMutation.isPending ? 'Queueing…' : 'Start parsing'}
                  </button>}
                {parseResultQuery.isLoading && <p className="muted">Loading extracted information…</p>}
                {parseResultQuery.isError && <p className="inline-error">Extracted information could not be loaded.</p>}
                {parseResultQuery.data && <>
                  {parseResultQuery.data.extracted_data.warnings.length > 0 && <p className="muted">Parser notes: {parseResultQuery.data.extracted_data.warnings.join(', ')}</p>}
                  <h3>Personal information</h3>
                  <dl className="extraction-list">
                    {Object.entries(parseResultQuery.data.extracted_data.personal).map(([field, value]) => <div key={field}><dt>{field.replaceAll('_', ' ')}</dt><dd>{value ?? 'Not found'}</dd></div>)}
                  </dl>
                  <h3>Skills</h3><div className="skill-row">{Object.values(parseResultQuery.data.extracted_data.skills).flat().length
                    ? Object.values(parseResultQuery.data.extracted_data.skills).flat().map(skill => <span key={skill}>{skill}</span>)
                    : <span>No skills extracted</span>}</div>
                  {parseResultQuery.data.extracted_data.education.length > 0 && <><h3>Education</h3>{parseResultQuery.data.extracted_data.education.map((item, index) => <p key={`${item.institution}-${index}`}>{[item.degree, item.field_of_study, item.institution].filter(Boolean).join(' · ') || 'Education record'}</p>)}</>}
                  {parseResultQuery.data.extracted_data.experience.length > 0 && <><h3>Experience</h3>{parseResultQuery.data.extracted_data.experience.map((item, index) => <p key={`${item.company}-${index}`}><b>{item.title ?? 'Role not specified'}</b>{item.company ? ` · ${item.company}` : ''}<br />{item.responsibilities.join(' · ')}</p>)}</>}
                  {parseResultQuery.data.extracted_data.projects.length > 0 && <><h3>Projects</h3>{parseResultQuery.data.extracted_data.projects.map((item, index) => <p key={`${item.name}-${index}`}><b>{item.name ?? 'Project'}</b>{item.description ? ` — ${item.description}` : ''}</p>)}</>}
                  <h3>Review before applying</h3>
                  <p className="muted">Nothing is written to the candidate profile until you select fields and approve them.</p>
                  <div className="review-field-grid">{reviewableFields.map(([key, label]) => {
                    const available = hasExtractedValue(key)
                    const mismatchedEmail = key === 'email' && Boolean(parsedData?.personal.email && !available)
                    return <label key={key} className="check-row"><input type="checkbox" checked={selectedFields.includes(key)} disabled={!available} onChange={() => toggleReviewField(key)} />{label}{!available && <small> · {mismatchedEmail ? 'does not match account email' : 'no usable value'}</small>}</label>
                  })}</div>
                  <button className="primary-button" type="button" disabled={!selectedFields.length || approvalMutation.isPending} onClick={() => approvalMutation.mutate()}>
                    {approvalMutation.isPending ? 'Applying selected data…' : 'Approve selected fields'}
                  </button>
                  {approvalMutation.isSuccess && <p className="inline-success"><CheckCircle2 size={16} />Selected fields were applied to the candidate profile.</p>}
                </>}
              </>}
          </section>
        </div>
      </>}
  </>
}
