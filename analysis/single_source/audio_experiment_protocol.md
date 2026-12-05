# Controlled ESP32 Audio Experiment Protocol

## Purpose

Collect labelled feature-envelope data for detector evaluation without storing raw audio. Scene labels describe intervals; manually marked discrete claps provide event ground truth.

## Setup

Keep the ESP32 location, orientation, microphone gain, serial host and room fixed. Synchronise the host clock before starting. Run the existing serial receiver and the experiment logger together. Record the ESP32 session ID in the label file.

## Sequence

Repeat the following sequence three times, leaving 10 seconds of quiet transition between stages:

1. Quiet background: 60 seconds.
2. Normal speech: 60 seconds at a fixed marked position.
3. Deliberate clapping: 10 isolated claps, at least 2 seconds apart. Press the event key at each clap.
4. Background music: 60 seconds at a documented device volume and distance.
5. Return to quiet: 60 seconds.

Use `python scripts/audio_experiment_logger.py --output data/experiment/audio_labels.csv`. Press Enter to start or end each scene; press `e` immediately for each deliberately generated discrete event. The logger records UTC host timestamps and does not synthesize sensor results.

## Later validation

Match detected and labelled discrete events using a declared tolerance, initially ±0.5 s. One detection can match at most one label. Precision is TP/(TP+FP), Recall is TP/(TP+FN), and F1 is their harmonic mean. Detection latency is detected start minus labelled event time. Report unmatched detections, unmatched labels and the tolerance. Scene intervals are not individual-event ground truth.
