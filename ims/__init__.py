"""IMS: opening-momentum (A) and lead-market (B) status for the RVOL tab. A self-contained add-on.

It is a Python version of modules A and B of the "Intraday Momentum Suite" Pine indicator, checked against that indicator's own output in VELA.
Nothing else imports this package except the lines in app.py tagged "IMS" and the IMS block in web/rvol.html.
To remove it: delete the ims/ folder, those tagged lines and the IMS block in web/rvol.html. The RVOL engine (rvx) does not depend on it.
"""
