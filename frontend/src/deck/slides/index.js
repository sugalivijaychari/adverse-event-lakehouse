// The slides, in the order they are shown, each with what the presenter says on it.
import { NOTES } from '../notes.js'
import { ArchitectureSlide, MedallionSlide, ProblemSlide, TitleSlide } from './intro.jsx'
import { BronzeSlide, ExtractorSlide, GoldSlide, QuarantineSlide, SilverSlide } from './pipeline.jsx'
import { AwsSlide, DatabricksSlide, ReliabilitySlide, WarehouseSlide } from './platform.jsx'
import { ClosingSlide, ProductionSlide, RoleSlide } from './close.jsx'

export const SLIDES = [
  { View: TitleSlide, notes: NOTES.title },
  { View: ProblemSlide, notes: NOTES.problem },
  { View: MedallionSlide, notes: NOTES.medallion },
  { View: ArchitectureSlide, notes: NOTES.architecture },
  { View: BronzeSlide, notes: NOTES.bronze },
  { View: SilverSlide, notes: NOTES.silver },
  { View: ExtractorSlide, notes: NOTES.extractor },
  { View: GoldSlide, notes: NOTES.gold },
  { View: QuarantineSlide, notes: NOTES.quarantine },
  { View: ReliabilitySlide, notes: NOTES.reliability },
  { View: WarehouseSlide, notes: NOTES.warehouse },
  { View: DatabricksSlide, notes: NOTES.databricks },
  { View: AwsSlide, notes: NOTES.aws },
  { View: RoleSlide, notes: NOTES.role },
  { View: ProductionSlide, notes: NOTES.production },
  { View: ClosingSlide, notes: NOTES.closing },
]
