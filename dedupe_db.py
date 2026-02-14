from app import db, Internship, app

def dedupe_internships():
    seen = set()
    to_delete = []
    all_internships = Internship.query.order_by(Internship.id).all()
    for row in all_internships:
        key = (row.company.strip().lower(), row.title.strip().lower())
        if key in seen:
            to_delete.append(row)
        else:
            seen.add(key)
    print(f"Found {len(to_delete)} duplicates to delete.")
    for row in to_delete:
        db.session.delete(row)
    db.session.commit()
    print("Duplicates removed from database.")

if __name__ == "__main__":
    with app.app_context():
        dedupe_internships()
