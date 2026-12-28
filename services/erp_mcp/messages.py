"""Text the ERP server and the ops agent must agree on."""

# Sent when the database can't be reached or a query breaks. Never sent for a refused request
# (a bad date range, a rejected query): those carry their own reason.
ERP_UNAVAILABLE = "The ERP could not be reached or the query failed; try again later."
