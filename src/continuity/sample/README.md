# Gatehouse

A synthetic session clock. Sessions last 900 seconds from issuance.
Reject timestamps in the future. A session is invalid at its exact expiry.
Use integer UTC seconds and no network services.

Run `python test_expiry.py`. This fixture deliberately contains a boundary error.
