"""Complaint categories (intents), the department each routes to, and response targets."""

DEPARTMENTS = {
    "electricity": {"label": "Electricity", "dept": "Electricity Department (DISCOM)", "sla_hours": 24},
    "water":       {"label": "Water supply", "dept": "Water Supply and Sewerage Board", "sla_hours": 48},
    "roads":       {"label": "Roads", "dept": "Roads and Municipal Engineering", "sla_hours": 120},
    "sanitation":  {"label": "Sanitation", "dept": "Sanitation and Solid Waste Management", "sla_hours": 48},
    "drainage":    {"label": "Drainage", "dept": "Drainage and Sewerage Wing", "sla_hours": 72},
    "transport":   {"label": "Transport", "dept": "Public Transport Corporation", "sla_hours": 72},
    "health":      {"label": "Public health", "dept": "Public Health Department", "sla_hours": 24},
    "safety":      {"label": "Public safety", "dept": "Police / Public Safety Control Room", "sla_hours": 4},
}
LABELS = list(DEPARTMENTS)

PRIORITIES = ["low", "medium", "high", "critical"]
STATUSES = ["Registered", "Sent to department", "In progress", "Resolved"]
