/**
 * A titled panel. Used for every grouped block on the application pages:
 *
 *   <Panel title="Recent analyses" icon={Activity} actions={<Link …/>}>
 *     …body…
 *   </Panel>
 *
 * `flush` skips the padded body when the child is a full-width table or list.
 */
export default function Panel({ title, icon: Icon, actions, children, flush = false, id }) {
  return (
    <section className="gs-card" aria-labelledby={title ? id || undefined : undefined}>
      {title && (
        <header className="gs-card-head">
          <h3 className="gs-card-title" id={id}>
            {Icon && <Icon size={12} aria-hidden="true" />}
            {title}
          </h3>
          {actions}
        </header>
      )}
      {flush ? children : <div className="gs-card-body">{children}</div>}
    </section>
  )
}
