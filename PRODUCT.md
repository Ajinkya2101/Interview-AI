# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Plain HTML/CSS/JS served as static files by a Python FastAPI backend (user's choice). SQLite for storage. LLM: Google Gemini 2.5 Flash on OCI Generative AI (Pro may be evaluated later).

## Users

Candidates applying to ACSE Solutions LLC for one of its open roles: Oracle OTM/GTM & Descartes OnDemand Consultant (USA onsite, Mexico / South America nearshore, India offshore) or Oracle Order Management Consultant (Pune, India). They pick the role, paste their CV, take a text-only interview with an AI interviewer, and then see their own evaluation. Recruiters / the hiring team read the same evaluation and the stored transcript.

## Product Purpose

A proof of concept for an AI-led, text-to-text screening interview. Success: a candidate can complete one interview end to end in a single session, the full transcript is stored, and a structured evaluation appears immediately after the interview ends.

## Capabilities and Constraints

- Single session, single candidate at a time; no accounts or auth (POC).
- CV is pasted as text; no file parsing.
- Each role has its own interview prompt in `prompts/`, registered in `backend/roles.py`. It produces a SCORING JSON at the end, which the backend stores and the evals screen renders.
- The evaluation is shown to the candidate (confirmed by the user).

## Brand Commitments

The user pinned the look: very minimal, nothing fancy or over the top. It is a POC.

## Evidence on Hand

No logos, brand assets, or real candidate data are in the repo. Do not invent customers, client names, compensation, or other claims the job description does not make.

## Product Principles

- The interview leads; the interface stays out of the way.
- Nothing typed is lost: every turn is stored.
- Scores are explained, not just shown.
