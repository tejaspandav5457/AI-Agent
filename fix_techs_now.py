import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), 'backend')))
os.chdir(os.path.join(os.path.dirname(__file__), 'backend'))
from app.database import SessionLocal
from app.models import Technician, Device

def fix_technicians():
    db = SessionLocal()
    try:
        VALID_TECHNICIANS = ["Shrimanta", "Utkarsh", "Ravi", "Pavan", "Ahemad", "Vijay", "Geetanshu"]
        
        # Get all technicians currently in DB
        all_techs = db.query(Technician).all()
        valid_ids = []
        
        for tech in all_techs:
            # Map Ahmad to Ahemad if it exists
            if tech.name == "Ahmad":
                tech.name = "Ahemad"
                db.commit()
                
            if tech.name in VALID_TECHNICIANS:
                valid_ids.append(tech.id)
            else:
                print(f"Removing invalid technician: {tech.name} (ID: {tech.id})")
                
                # Unassign their devices
                db.query(Device).filter(Device.technician_id == tech.id).update({"technician_id": None})
                
                # Delete the technician
                db.delete(tech)
                
        db.commit()
        
        # Ensure all 7 exist
        existing_names = [t.name for t in db.query(Technician).all()]
        for v in VALID_TECHNICIANS:
            if v not in existing_names:
                print(f"Adding missing valid technician: {v}")
                new_tech = Technician(name=v, mobile_number="+910000000000", whatsapp_number="+910000000000")
                db.add(new_tech)
                
        db.commit()
        print("Technicians fixed.")
    finally:
        db.close()

if __name__ == '__main__':
    fix_technicians()
