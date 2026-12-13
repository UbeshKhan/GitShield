import Hero from '../components/Hero.jsx'
import FeatureGrid from '../components/FeatureGrid.jsx'
import LogGuardPanel from '../components/LogGuardPanel.jsx'
import CodeSection from '../components/CodeSection.jsx'
import Coverage from '../components/Coverage.jsx'
import Evidence from '../components/Evidence.jsx'
import Faq from '../components/Faq.jsx'
import CtaBand from '../components/CtaBand.jsx'

/**
 * The public GitShield homepage.
 *
 * Section order follows the reference template: hero, capability strip,
 * numbered feature columns, one wide product panel, a code section, three
 * coverage cards, an evidence grid, the FAQ and the closing call to action.
 */
export default function Home() {
  return (
    <>
      <Hero />
      <FeatureGrid />
      <LogGuardPanel />
      <CodeSection />
      <Coverage />
      <Evidence />
      <Faq />
      <CtaBand />
    </>
  )
}
