from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session
import openai
import os
import requests
from database import engine, get_db
from models import Base, Recommendation

app = FastAPI(title="StyleSense API", description="Generative AI-Powered Fashion Recommendation System")

# Create database tables
Base.metadata.create_all(bind=engine)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],  # React dev server
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Set API keys
openai.api_key = os.getenv("OPENAI_API_KEY")
HUGGINGFACE_API_KEY = os.getenv("HUGGINGFACE_API_KEY")  # For Hugging Face API
MOCK_MODE = os.getenv("MOCK_MODE", "false").lower() == "true"
AI_PROVIDER = os.getenv("AI_PROVIDER", "huggingface")  # Default to Hugging Face

# No model loading needed for API-based approach

class RecommendationRequest(BaseModel):
    user_input: str

@app.post("/recommend")
async def get_recommendations(request: RecommendationRequest, db: Session = Depends(get_db)):
    try:
        if AI_PROVIDER == "mock" or MOCK_MODE:
            # Mock response for testing
            mock_responses = [
                "For a casual summer outfit, I recommend: a light cotton t-shirt in pastel colors, comfortable denim shorts, white sneakers, and a wide-brim hat for sun protection. Add some layered necklaces for a trendy touch!",
                "Summer casual vibes: Flowy maxi dress in floral prints, espadrille sandals, oversized sunglasses, and a crossbody bag. Keep it light and breezy!",
                "Go for: Linen button-up shirt, chinos in neutral tones, loafers, and a lightweight blazer. Perfect for casual summer outings with a polished look."
            ]
            import random
            recommendation_text = random.choice(mock_responses)
        elif AI_PROVIDER == "huggingface":
            # Hugging Face API call
            if not HUGGINGFACE_API_KEY:
                raise HTTPException(status_code=500, detail="Hugging Face API key not configured")

            api_url = "https://api-inference.huggingface.co/models/microsoft/DialoGPT-medium"
            headers = {"Authorization": f"Bearer {HUGGINGFACE_API_KEY}"}

            # Create a fashion-focused prompt
            prompt = f"User wants fashion recommendations for: {request.user_input}. As a fashion stylist, recommend outfits and accessories."

            payload = {
                "inputs": prompt,
                "parameters": {
                    "max_length": 200,
                    "temperature": 0.7,
                    "do_sample": True
                }
            }

            response = requests.post(api_url, headers=headers, json=payload)
            if response.status_code == 200:
                result = response.json()
                if isinstance(result, list) and len(result) > 0:
                    recommendation_text = result[0].get('generated_text', '').replace(prompt, '').strip()
                    if not recommendation_text:
                        recommendation_text = f"For {request.user_input}, I recommend comfortable, stylish pieces that match current trends."
                else:
                    recommendation_text = f"For {request.user_input}, consider classic pieces with modern accessories."
            else:
                raise HTTPException(status_code=500, detail=f"Hugging Face API error: {response.status_code}")
        else:
            # Real OpenAI API call
            client = openai.OpenAI(api_key=openai.api_key)
            response = client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "system", "content": "You are a fashion stylist AI. Provide personalized fashion recommendations based on user input."},
                    {"role": "user", "content": request.user_input}
                ],
                max_tokens=500
            )
            recommendation_text = response.choices[0].message.content.strip()

        # Save to database
        db_recommendation = Recommendation(
            user_input=request.user_input,
            ai_response=recommendation_text
        )
        db.add(db_recommendation)
        db.commit()
        db.refresh(db_recommendation)

        return {"recommendation": recommendation_text, "id": db_recommendation.id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/")
async def root():
    return {"message": "Welcome to StyleSense API"}

@app.get("/recommendations")
async def get_all_recommendations(skip: int = 0, limit: int = 10, db: Session = Depends(get_db)):
    recommendations = db.query(Recommendation).offset(skip).limit(limit).all()
    return {"recommendations": [
        {
            "id": rec.id,
            "user_input": rec.user_input,
            "ai_response": rec.ai_response,
            "created_at": rec.created_at
        } for rec in recommendations
    ]}

@app.get("/recommendations/{recommendation_id}")
async def get_recommendation(recommendation_id: int, db: Session = Depends(get_db)):
    recommendation = db.query(Recommendation).filter(Recommendation.id == recommendation_id).first()
    if not recommendation:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    return {
        "id": recommendation.id,
        "user_input": recommendation.user_input,
        "ai_response": recommendation.ai_response,
        "created_at": recommendation.created_at
    }
