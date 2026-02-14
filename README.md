Smart Internship Portal
=======================

Quick Start
- pip install -r requirements.txt
- python app.py
- Open http://localhost:5000

Structure
- app.py (Flask app and routes)
- templates/ (student, admin, company, common)
- static/, uploads/, instance/
- utils/ (Project_Report.txt, ROUTE_REDIRECTS.txt, route_checker.py)
- exports/ (archived CSV exports)

Routes (summary)
- / (landing)
- /student/login → /student/dashboard on success
- /internships (listings), /browse (view-only)
- /apply_ajax (POST) student-only
- /admin/login → /admin/dashboard (next=company supported)
- /admin/dashboard, /admin/applications, /admin/manage_users
- /company/register, /company/dashboard, /company/internships, /company/internships/<id>

See utils/ROUTE_REDIRECTS.txt and utils/Project_Report.txt for details.
