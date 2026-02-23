from fastapi import FastAPI, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from datetime import datetime
from typing import List, Optional
import os
from dotenv import load_dotenv
import firebase_admin
from firebase_admin import credentials, firestore

load_dotenv()

# Initialize FastAPI
app = FastAPI(title="Car Sharing App API")

# CORS - allow requests from your React Native app
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Firebase (you'll set this up later)
try:
    # If running locally with service account
    if os.path.exists("serviceAccountKey.json"):
        cred = credentials.Certificate("serviceAccountKey.json")
        firebase_admin.initialize_app(cred)
    db = firestore.client()
except Exception as e:
    print(f"Firebase not initialized yet: {e}")
    db = None

# ==================== DATA MODELS ====================

class Booking(BaseModel):
    id: Optional[str] = None
    user_name: str
    car_number: int  # 1 or 2
    start_date: str  # "2024-02-25"
    start_time: str  # "08:00"
    end_date: str    # "2024-02-25"
    end_time: str    # "20:00"
    notes: Optional[str] = None

class Car(BaseModel):
    id: Optional[str] = None
    car_number: int
    name: str  # "Car A" or "Car B"
    status: str  # "available", "booked"

class User(BaseModel):
    id: Optional[str] = None
    name: str
    phone: Optional[str] = None

# ==================== UTILITY FUNCTIONS ====================

def bookings_overlap(booking1: Booking, booking2: Booking) -> bool:
    """Check if two bookings overlap in time"""
    start1 = datetime.fromisoformat(f"{booking1.start_date}T{booking1.start_time}")
    end1 = datetime.fromisoformat(f"{booking1.end_date}T{booking1.end_time}")
    start2 = datetime.fromisoformat(f"{booking2.start_date}T{booking2.start_time}")
    end2 = datetime.fromisoformat(f"{booking2.end_date}T{booking2.end_time}")
    
    return start1 < end2 and start2 < end1

# ==================== HEALTH CHECK ====================

@app.get("/health")
async def health():
    """Simple health check"""
    return {"status": "ok", "message": "Car Sharing API is running"}

# ==================== BOOKINGS ENDPOINTS ====================

@app.post("/bookings")
async def create_booking(booking: Booking):
    """Create a new car booking"""
    if not db:
        raise HTTPException(status_code=500, detail="Database not initialized")
    
    # Get all bookings for this car
    bookings_ref = db.collection("bookings")
    existing = bookings_ref.where("car_number", "==", booking.car_number).stream()
    
    # Check for conflicts
    for doc in existing:
        existing_booking = doc.to_dict()
        existing_booking["id"] = doc.id
        if bookings_overlap(booking, Booking(**existing_booking)):
            raise HTTPException(
                status_code=400, 
                detail=f"Car {booking.car_number} is already booked during this time"
            )
    
    # Save to Firebase
    doc_ref = db.collection("bookings").add({
        "user_name": booking.user_name,
        "car_number": booking.car_number,
        "start_date": booking.start_date,
        "start_time": booking.start_time,
        "end_date": booking.end_date,
        "end_time": booking.end_time,
        "notes": booking.notes or "",
        "created_at": datetime.now().isoformat()
    })
    
    return {
        "id": doc_ref[1].id,
        "message": "Booking created successfully",
        "booking": booking.dict()
    }

@app.get("/bookings")
async def get_all_bookings(car_number: Optional[int] = None):
    """Get all bookings, optionally filtered by car"""
    if not db:
        raise HTTPException(status_code=500, detail="Database not initialized")
    
    bookings_ref = db.collection("bookings")
    
    if car_number:
        query = bookings_ref.where("car_number", "==", car_number)
    else:
        query = bookings_ref
    
    bookings = []
    for doc in query.order_by("start_date").stream():
        booking = doc.to_dict()
        booking["id"] = doc.id
        bookings.append(booking)
    
    return {"bookings": bookings, "count": len(bookings)}

@app.get("/bookings/{booking_id}")
async def get_booking(booking_id: str):
    """Get a specific booking"""
    if not db:
        raise HTTPException(status_code=500, detail="Database not initialized")
    
    doc = db.collection("bookings").document(booking_id).get()
    if not doc.exists:
        raise HTTPException(status_code=404, detail="Booking not found")
    
    booking = doc.to_dict()
    booking["id"] = doc.id
    return booking

@app.delete("/bookings/{booking_id}")
async def delete_booking(booking_id: str):
    """Delete a booking"""
    if not db:
        raise HTTPException(status_code=500, detail="Database not initialized")
    
    db.collection("bookings").document(booking_id).delete()
    return {"message": "Booking deleted successfully"}

@app.put("/bookings/{booking_id}")
async def update_booking(booking_id: str, booking: Booking):
    """Update a booking"""
    if not db:
        raise HTTPException(status_code=500, detail="Database not initialized")
    
    # Check if booking exists
    doc = db.collection("bookings").document(booking_id).get()
    if not doc.exists:
        raise HTTPException(status_code=404, detail="Booking not found")
    
    # Update the booking
    db.collection("bookings").document(booking_id).update({
        "user_name": booking.user_name,
        "car_number": booking.car_number,
        "start_date": booking.start_date,
        "start_time": booking.start_time,
        "end_date": booking.end_date,
        "end_time": booking.end_time,
        "notes": booking.notes or "",
        "updated_at": datetime.now().isoformat()
    })
    
    return {"message": "Booking updated successfully", "id": booking_id}

# ==================== CARS ENDPOINTS ====================

@app.get("/cars")
async def get_cars():
    """Get all cars"""
    cars = [
        {"id": "car_1", "car_number": 1, "name": "Car A", "status": "available"},
        {"id": "car_2", "car_number": 2, "name": "Car B", "status": "available"}
    ]
    return {"cars": cars}

# ==================== AVAILABILITY CHECK ====================

@app.get("/check-availability")
async def check_availability(car_number: int, start_date: str, start_time: str, end_date: str, end_time: str):
    """Check if a car is available for given time slot"""
    if not db:
        raise HTTPException(status_code=500, detail="Database not initialized")
    
    temp_booking = Booking(
        user_name="check",
        car_number=car_number,
        start_date=start_date,
        start_time=start_time,
        end_date=end_date,
        end_time=end_time
    )
    
    bookings_ref = db.collection("bookings")
    existing = bookings_ref.where("car_number", "==", car_number).stream()
    
    for doc in existing:
        existing_booking = doc.to_dict()
        existing_booking["id"] = doc.id
        if bookings_overlap(temp_booking, Booking(**existing_booking)):
            return {"available": False, "message": "Car is already booked"}
    
    return {"available": True, "message": "Car is available"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
