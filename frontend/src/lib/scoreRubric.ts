import type { ScoreBreakdownKey } from '../types/media';

/** The AI critic's grading rubric. Must match SCORE_RUBRIC_MAX in backend/app/specs/outputs.py. */
export const SCORE_RUBRIC: { key: ScoreBreakdownKey; label: string; max: number; asks: string }[] = [
  {
    key: 'hook_and_title',
    label: 'Hook & title',
    max: 30,
    asks: 'Does the title sound human, say something specific to this video, and make people want to click?',
  },
  {
    key: 'discoverability',
    label: 'Discoverability',
    max: 25,
    asks: "Are your video's keywords used, and do the hashtags/tags follow the playbook?",
  },
  {
    key: 'formatting',
    label: 'Formatting',
    max: 25,
    asks: 'Does it read natively on this platform and avoid the "things to avoid"?',
  },
  {
    key: 'factual_accuracy',
    label: 'Factual accuracy',
    max: 20,
    asks: 'Does every claim come from your video or notes, with nothing invented?',
  },
];

/** Score is limited to this when the draft breaks a hard platform rule. */
export const VIOLATION_SCORE_CAP = 65;
/** Every category must reach this % of its max. Must match CATEGORY_PASS_PERCENT in backend/app/specs/outputs.py. */
export const CATEGORY_PASS_PERCENT = 90;
