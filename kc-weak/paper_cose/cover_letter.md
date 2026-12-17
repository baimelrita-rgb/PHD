Dear Editors of Computers & Security,

We submit the manuscript "Learning Multi-Stage Sigma Correlation Rules from Weakly-Labeled Logs" for consideration as a full research article.

Security operations centers rely on hand-written correlation rules, and the rules that capture multi-stage attacks are
the hardest to write. Machine-learned detectors promise to remove this burden but need labels defenders do not have,
produce scores rather than reviewable rules, and raise too many false alarms. The manuscript shows that the rules
themselves can be learned, in the open Sigma format, from the supervision a defender realistically has after an
incident or a red-team exercise: which ten-minute periods contained which attack stage.

The main findings are:
- On twelve Linux testbeds (AIT Log Data Sets), the learned rules detect 78% of attack-stage windows at 0.03 benign
  alert episodes per day; a neural multiple-instance detector trained on the same labels finds 42% at a matched alarm
  rate (12/12 testbeds, p = 0.0005) and needs 30-460x more alert episodes to reach the same recall.
- On an independent Windows dataset with real benign use (ATLASv2), rules learned on one exploit family detect 69% of
  the attack windows of the other family, against at most 40% for linear, attention-based and tree-based detectors
  trained on the same labels (10/10 scenarios, Holm-adjusted p < 0.05).
- The learned rules match the 1,798-rule SigmaHQ community library at two thirds of its alert volume, name the
  attack stage, which the library does for only 28% of attack windows, and far exceed the alerts of the
  commercial EDR that recorded the data.
- Rules over general event classes are robust to tool substitution, and an observability analysis shows that the
  remaining errors stem from what the logs record rather than from the weak supervision.
- Every learned policy is exported as standard Sigma correlation rules, validates with pySigma, and converts to
  Splunk SPL with the official backend; conclusions are stable under perturbed training labels.

We believe the work fits the journal's focus on practical, evidence-based security: it addresses detection
engineering in SOCs, reports alert rates alongside detection rates, and releases deployable artifacts. All datasets
are public, and code, configurations and policies will be released.

The manuscript is not under consideration elsewhere. The research idea and architecture are the authors' own; the AI
coding assistant Claude Code was used to write the implementation code and to write and phrase the text, as declared
in the manuscript.

Sincerely,
Margarita Baimel (corresponding author, baimelrita@gmail.com), Department of Computer Systems, Tallinn University of Technology, Estonia
Eduard Petlenkov, Department of Computer Systems, Tallinn University of Technology, Estonia
Dmitry Baimel, Department of Electrical and Electronics Engineering, Shamoon College of Engineering, Israel
