import { ArrowRight, BriefcaseBusiness, FileSearch, GitBranch, UsersRound } from 'lucide-react'
import { Link } from 'react-router-dom'

const features = [
  {
    icon: BriefcaseBusiness,
    title: 'Post jobs and collect applications',
    description: 'Publish roles to a careers page and keep incoming applications organized by job.',
  },
  {
    icon: FileSearch,
    title: 'Review resumes with context',
    description: 'Keep resume versions, structured details, and explainable applicant comparisons close together.',
  },
  {
    icon: GitBranch,
    title: 'Move hiring forward as a team',
    description: 'Track candidate stages, coordinate interviews, and keep feedback with the application.',
  },
]

export function LandingPage() {
  return (
    <div className="public-shell landing-shell">
      <header className="public-header landing-header">
        <Link className="brand public-brand" to="/" aria-label="HireFlow home">
          <span className="brand-mark">H</span><span>HireFlow</span>
        </Link>
        <nav aria-label="Main navigation">
          <Link to="/careers/jobs">Explore jobs</Link>
          <Link className="secondary-button" to="/login">Sign in</Link>
          <Link className="primary-button" to="/signup">Candidate sign up</Link>
        </nav>
      </header>

      <main>
        <section className="landing-hero">
          <div className="landing-copy">
            <p className="eyebrow">A clearer way to hire</p>
            <h1>Bring every part of hiring into focus.</h1>
            <p className="landing-intro">
              HireFlow brings jobs, applications, resume review, and interviews into one
              organized workspace for hiring teams and candidates.
            </p>
            <div className="landing-actions">
              <Link className="primary-button" to="/signup">Create candidate account <ArrowRight size={16} /></Link>
              <Link className="secondary-button" to="/login">Sign in to your workspace</Link>
            </div>
            <p className="landing-note">Hiring team? Sign in to your organization account.</p>
          </div>

          <div className="landing-workflow" aria-label="HireFlow hiring workflow overview">
            <div className="landing-workflow-top">
              <span className="eyebrow">One connected workflow</span>
              <UsersRound size={20} aria-hidden="true" />
            </div>
            <h2>From open role to next step.</h2>
            <div className="landing-steps">
              {[
                ['01', 'Publish a role', 'Share it on your careers page'],
                ['02', 'Review applicants', 'Keep resumes and details together'],
                ['03', 'Coordinate hiring', 'Track stages, interviews, and feedback'],
              ].map(([number, title, description]) => (
                <div className="landing-step" key={number}>
                  <span className="landing-step-number">{number}</span>
                  <div><b>{title}</b><small>{description}</small></div>
                  <ArrowRight size={16} aria-hidden="true" />
                </div>
              ))}
            </div>
            <Link className="landing-workflow-link" to="/careers/jobs">See open opportunities <ArrowRight size={15} /></Link>
          </div>
        </section>

        <section className="landing-features" aria-labelledby="landing-features-title">
          <div className="landing-section-heading">
            <p className="eyebrow">Everything in one place</p>
            <h2 id="landing-features-title">A practical workspace for better hiring.</h2>
          </div>
          <div className="landing-feature-grid">
            {features.map(({ icon: Icon, title, description }) => (
              <article className="landing-feature" key={title}>
                <span className="landing-feature-icon"><Icon size={20} aria-hidden="true" /></span>
                <h3>{title}</h3>
                <p>{description}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="landing-candidate-cta">
          <div>
            <p className="eyebrow">Your next opportunity starts here</p>
            <h2>Find a role that fits your next step.</h2>
            <p>Browse open positions, apply through the careers page, and follow your application progress.</p>
          </div>
          <Link className="primary-button" to="/careers/jobs">Browse open jobs <ArrowRight size={16} /></Link>
        </section>
      </main>
      <footer className="landing-footer">
        <Link className="brand public-brand" to="/"><span className="brand-mark">H</span><span>HireFlow</span></Link>
        <span>Hiring, organized around people.</span>
      </footer>
    </div>
  )
}
