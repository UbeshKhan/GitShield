import { workflow } from '../content/site.js'

/**
 * The API handshake in the reference's code-panel style: two framed code
 * columns, then three cards with green corner brackets.
 */
export default function CodeSection() {
  return (
    <section className="mkt-section" id="how-it-works" aria-labelledby="mkt-workflow-title">
      <div className="mkt-section-head">
        <span className="mkt-eyebrow">{workflow.eyebrow}</span>
        <h2 id="mkt-workflow-title" className="mkt-h2">
          {workflow.title}
        </h2>
        <p className="mkt-lead">{workflow.lead}</p>
      </div>

      <div className="mkt-code">
        <div className="mkt-code-col">
          <span className="mkt-code-label">Request</span>
          <div className="mkt-code-lines">
            {workflow.request.map((line, index) => (
              <div className="mkt-code-line" key={`${line.t}-${index}`} data-tone={line.tone || 'plain'}>
                <span className="mkt-code-num">{index + 1}</span>
                <span>{line.t}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="mkt-code-col">
          <span className="mkt-code-label">Response</span>
          <div className="mkt-code-lines">
            {workflow.report.map((line, index) => (
              <div className="mkt-code-line" key={`${line.t}-${index}`} data-tone={line.tone || 'plain'}>
                <span className="mkt-code-num">{index + 1}</span>
                <span>{line.t}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="mkt-bracket-grid">
        {workflow.cards.map((card, index) => (
          <article
            key={card.title}
            className="mkt-bracket mkt-reveal"
            style={{ '--delay': `${index * 80}ms` }}
          >
            <span className="mkt-bracket-label">{card.label}</span>
            <h3 className="mkt-h3">{card.title}</h3>
            <p className="mkt-body">{card.body}</p>
          </article>
        ))}
      </div>
    </section>
  )
}
