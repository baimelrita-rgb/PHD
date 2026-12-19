Dear Editor-in-Chief,

We submit "Learning Multi-Stage Sigma Correlation Rules from Weakly-Labeled Logs" for consideration in ACM Transactions on Privacy and Security.

The paper addresses a practical gap in security operations: correlation rules for multi-stage attacks are written by hand, while learned detectors are hard to audit and deploy. We show that deployable Sigma correlation rules can be learned from weak, period-level attack labels under an explicit false-positive budget. The main findings are:

- On twelve Linux testbeds (AIT Log Data Sets), the learned rules detect 78% of attack-stage windows at 0.03 benign alert episodes per day. A multiple-instance-learning detector at a matched alarm rate detects 42% (12/12 testbeds), and the public SigmaHQ library detects 32%.
- On ATLASv2 Windows endpoint telemetry, rules transfer across exploit families (69% recall), while linear MIL, attention MIL and boosted trees reach at most 40% at comparable alarm rates. Scored without regard to the tactic, the rules are statistically on par with the 1,798-rule SigmaHQ library at two thirds of its alert volume.
- Deployed next to the library, the learned rules act as a confirmation filter that removes 37-48% of SigmaHQ's benign alerts without losing a detected attack window (8/10 scenarios fewer alerts, none more; p=0.008), and the union of both dominates the library in recall and alert volume.
- The ranking is unchanged under perturbed training labels. Every learned policy validates as Sigma and converts to SIEM queries (Splunk, 72/72 rules).

We state the limitations openly. The AIT datasets served for development and ATLASv2 is the only clean confirmation set. In-distribution, a linear MIL detector is ahead of the rules. Label-free event classes do not transfer to endpoint telemetry.

The manuscript is original, is not under consideration elsewhere, and has no prior publication. Code, configurations, run logs and all learned policies will be released. Generative-AI assistance is disclosed in the Acknowledgments.

Sincerely,
Margarita Baimel (corresponding author), Tallinn University of Technology
baimelrita@gmail.com
on behalf of Eduard Petlenkov and Dmitry Baimel
