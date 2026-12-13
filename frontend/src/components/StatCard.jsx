/**
 * A compact metric block used inside panels: label, value, optional icon and
 * one line of context that names the source of the number.
 */
export default function StatCard({ icon: Icon, label, value, hint, tone = 'default' }) {
  return (
    <div className="gs-stat">
      <div className="gs-stat-top">
        <span className="gs-stat-label">{label}</span>
        {Icon && (
          <span className="gs-stat-icon">
            <Icon size={13} aria-hidden="true" />
          </span>
        )}
      </div>
      <p className="gs-stat-value" data-tone={tone}>
        {value}
      </p>
      {hint && <p className="gs-stat-hint">{hint}</p>}
    </div>
  )
}
