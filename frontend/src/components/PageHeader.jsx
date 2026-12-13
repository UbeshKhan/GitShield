/**
 * Page header: small mono eyebrow, title, description and a right-hand action
 * slot. Every app page uses it so the vertical rhythm stays the same.
 */
export default function PageHeader({ eyebrow, title, description, actions }) {
  return (
    <div className="gs-page-head">
      <div className="gs-page-head-text">
        {eyebrow && <span className="gs-eyebrow">{eyebrow}</span>}
        <h2 className="gs-h1">{title}</h2>
        {description && <p className="gs-sub">{description}</p>}
      </div>
      {actions && <div className="gs-actions">{actions}</div>}
    </div>
  )
}
