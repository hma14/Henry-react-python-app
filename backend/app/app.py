# cSpell: disable

import sys
import os
from unittest import result
import joblib
import json
import pandas as pd
import numpy as np
import requests
from flask import Flask, jsonify, request, Response
from flask_cors import CORS   # Import the CORS module
from ai_model_training.predict_lottery_draw import predict_lottery_draw
from config import Config
from openai_api import get_openai_response, get_string_response
from datetime import datetime
from sqlalchemy import and_, or_, func, desc 
from sqlalchemy.orm import joinedload
from flask_sqlalchemy import SQLAlchemy 
#from models.models import db, BC49, LottoMax, Lotto649, Numbers, LottoType, DailyGrand, DailyGrand_GrandNumber
from models.models import *
from potential_draws import PotentialDraws
from pathlib import Path
from ai_preprocess_data.data_preprocess import preprocess_data

from ai_preprocess_data.gen_lotto_draws import *

from ai_model_training.scikit_learn_training import train_scikit_learn_model
from ai_model_training.train_ai_model_lstm import training_LSTM_model
 
from ai_prediction.ai_predict_next_draw import predict_next_draw
from ai_model_training.train_pipeline_model import train_pipeline_model    
from ai_model_training.train_ai_model_pipeline import training_lottery_model_Pipeline
from db.database import Database
from utils.generateImage import create_openai_image
from ai_prediction.plot import plot
from ai_prediction.plot_seaborn import plot_seaborn
from ai_model_training.train_ai_model_lgbm import train_ai_model_LightGBM

from utils.categorize_numbers import categorize_numbers
from utils.save_ai_image_from_url import save_ai_image_from_url
from utils.require_access_token import require_access_token
import logging
from werkzeug.utils import secure_filename
from routes.ImageMetadata import image_bp
from dotenv import load_dotenv
from db.get_prediction_from_db import get_prediction_from_db
from db.save_trainings_to_db import save_prediction_to_db
from db.training_type import TrainingType



sys.path.append(os.path.abspath(os.path.dirname(__file__)))
#print(sys.path)


app = Flask(__name__)

api_key = os.getenv("OPENAI_API_KEY")
#print("Loaded API key:", api_key)

# Register the blueprint
app.register_blueprint(image_bp, url_prefix="/images")

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s %(levelname)s: %(message)s',
    handlers=[
        logging.FileHandler('app.log'),  # Save logs to a file
        logging.StreamHandler()  # Also output to console (optional)
    ]
)
app.config.from_object(Config)
#print(app.config)   

PLOT_FOLDER = 'static/plots'



# frontend url: http://ai.lottotry.com
# CORS(app, resources={r'/api/*': {'origins': 'http://ai.lottotry.com'}})


# Load configuration based on environment variable
config_mode = os.getenv('FLASK_ENV', 'development')
if config_mode == 'production':
    app.config.from_object('config_prod.Config')
else:
    app.config.from_object('config_dev.Config')
CORS(app)

""" CORS(
    app,
    resources={
        r"/*": {
            "origins": [
                "http://localhost:3000",
                "http://localhost:5173",
                "http://ai.lottotry.com"
            ]
        }
    },
    allow_headers=["Content-Type", "Authorization"],
    methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"]
)
 """

#CORS(app, resources={r'/api/*': {'origins': 'http://ai.lottotry.com'}})


db.init_app(app)

# Make sure to allow file uploads
app.config['UPLOAD_FOLDER'] = 'uploads'
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

lotto_table_map = {
    1: 'BC49',
    2: 'Lotto649',
    3: 'LottoMax',
    4: 'DailyGrand'
}


def get_table_name(lotto_id):
    lotto_table_map = {
        1: 'BC49',
        2: 'Lotto649',
        3: 'LottoMax'
    }
    return lotto_table_map.get(lotto_id, 'Unknown')

#NET_API_URL = 'https://localhost:5006/api/' # no need to change in either dev or prod, just for remembering
NET_API_URL = 'https://api.lottotry.com/api/' 

@app.route('/api/signup', methods=['POST'])
def signup():
    response = requests.post(f'{NET_API_URL}auth/signup', json=request.json)
    return response.content, response.status_code
    
    
@app.route('/api/login', methods=['POST'])
def login():
    response = requests.post(f'{NET_API_URL}auth/login', json=request.json)
    return response.content, response.status_code


@app.route('/api/<path:path>', methods=['GET', 'POST', 'PUT', 'DELETE'])
def proxy(path):
    headers = {}
    authorization = request.headers.get("Authorization")

    if authorization:
        headers["Authorization"] = authorization
        
    response = requests.request(
        method=request.method,
        url=f'{NET_API_URL}{path}',
        params=request.args,
        headers=headers,
        json=request.get_json(silent=True)
    )
    return response.content, response.status_code

def training_model_lgbm(lotto_id, to_draw_number, version):
    table_name = get_table_name(lotto_id)
    X_new, top_hit_numbers, metrics, feature_importance = get_prediction_from_db(lotto_id, to_draw_number, version, TrainingType.LIGHTGBM.value)
    
    if X_new is None:            
        X_new, top_hit_numbers, model = train_ai_model_LightGBM(table_name, lotto_id, to_draw_number)
        save_prediction_to_db(lotto_id, to_draw_number, version, X_new, 
                              top_hit_numbers, 
                              feature_importance, metrics,
                              TrainingType.LIGHTGBM.value)
        top_hit_numbers = [to_py(x) for x in top_hit_numbers] if top_hit_numbers is not None else []
    
    return X_new, top_hit_numbers


@app.route('/api/predict_next_draw_lgbm', methods=['GET'])
def ai_predict_next_draw_lgbm():
    
    # Load the preprocessed data
    lotto_id = int(request.args.get('lotto_name', 1))
    to_draw_number = int(request.args.get('drawNumber', 1))
    num_range = get_lotto_number_range(lotto_name=lotto_id)
    version = 1   # ← change when retraining logic changes
    
    X_new, top_hit_numbers = training_model_lgbm(lotto_id, to_draw_number, version)
    img_base64 = plot(X_new, num_range, width=10, height=3)
    if top_hit_numbers is None :
        top_hit_numbers = []
    return jsonify({'image': img_base64, 'numbers': list(top_hit_numbers)})  


    


@app.route('/api/train_multi_models', methods=['GET'])
def train_multi_models():
    lotto_id = int(request.args.get('lotto_name', 1))
    to_draw_number = int(request.args.get('drawNumber', 1)) 
    num_range = get_lotto_number_range(lotto_name=lotto_id)
    table_name = get_table_name(lotto_id)
    version = 1   # ← change when retraining logic changes


    # Pipeline model
    X_new, top_hit_numbers_pipeline, metrics, feature_importance  = training_Model_pipeline(lotto_id, to_draw_number, version)
    
    # save the result to Plot image
    img_base64_pipeline = plot(X_new,num_range, width=10, height=2)
    
    #LSTM model
    X_new, top_hit_numbers_lstm = training_model_lstm(lotto_id, to_draw_number, version)   
    
    # save the result to Plot image
    img_base64_lstm = plot(X_new, num_range, width=10, height=2)
    
    #LightGBM model
    #X_new, top_hit_numbers_lgbm = train_ai_model_LightGBM(table_name, lotto_id, to_draw_number)
    
    X_new, top_hit_numbers_lgbm = training_model_lgbm(lotto_id, to_draw_number, version)
    
    img_base64_lgbm = plot(X_new, num_range, width=10, height=2)
    
    full_range = set(range(1, num_range + 1))
    top_hit_numbers = [top_hit_numbers_pipeline, top_hit_numbers_lstm, top_hit_numbers_lgbm]
    missed_numbers = sorted(full_range - {num for sublist in top_hit_numbers for num in sublist}, reverse=False)
    
    images = [img_base64_pipeline, img_base64_lstm, img_base64_lgbm]
    
    model_names = ['Pipeline', 'LSTM', 'LightGBM']
    
    return jsonify({'numbers': top_hit_numbers, 'images': images, 'metrics': metrics, 'feature_importance': feature_importance, 'missed_numbers':  missed_numbers, 'model_names': model_names})     
    

def to_py(v):
    if isinstance(v, (np.integer,)):
        return int(v)
    return float(v) if isinstance(v, (np.floating,)) else v


def training_Model_pipeline(lotto_id, to_draw_number, version):
    table_name = get_table_name(lotto_id)
    model_config = {
        'class_weight': 'balanced_subsample',
        'n_estimators': 200,
        'max_depth': 10,
        'sampling_ratio': 0.5
    }
    
    X_new, top_hit_numbers, metrics, feature_importance = get_prediction_from_db(lotto_id, to_draw_number, version, TrainingType.PIPELINE.value)

    if X_new is None:        
        X_train, X_test, y_train, y_test = preprocess_data(table_name, lotto_id, to_draw_number)
        
        if X_train is None or y_train is None or X_test is None or y_test is None:
            return jsonify({'error': 'Data preprocessing failed.'}), 500, None, None
        
        result = train_pipeline_model(X_train, y_train, model_config)
        predict_pipeline = result["predict_pipeline"]
        metrics = result["metrics"]
        feature_importance = result["feature_importance"]
        
        X_new, top_hit_numbers = predict_lottery_draw(predict_pipeline, X_test)
        save_prediction_to_db(lotto_id, to_draw_number, version, X_new, 
                              top_hit_numbers, 
                              feature_importance, metrics,
                              TrainingType.PIPELINE.value)
        top_hit_numbers = [to_py(x) for x in top_hit_numbers] if top_hit_numbers is not None else []
        
    return X_new, top_hit_numbers, metrics, feature_importance


@app.route('/api/train_lottery_model', methods=['GET'])
def train_lottery_model():
    lotto_id = int(request.args.get('lotto_name', 1))
    to_draw_number = int(request.args.get('drawNumber', 1)) 
    num_range = get_lotto_number_range(lotto_name=lotto_id)
    version = 1   # ← change when retraining logic changes
    
    X_new, top_hit_numbers, metrics, feature_importance  = training_Model_pipeline(lotto_id, to_draw_number, version)
    
    img_base64 = plot(X_new, num_range, width=10, height=3)
    if top_hit_numbers is None :
        top_hit_numbers = []
        
    
    return jsonify({'numbers': top_hit_numbers,  'image': img_base64, 'metrics': metrics, 'feature_importance': feature_importance })     


@app.route('/api/train_scikit_learn_model', methods=['GET'])
def scikit_learn_training_model():
    # Load the preprocessed data

    saved_dir = Path(__file__).resolve().parent /  'ai_preprocess_data' / 'saved_training_data'
    X_train_path = saved_dir / 'X_train.csv'
    if X_train_path.exists():
        X_train = pd.read_csv(X_train_path)

    X_test_path = saved_dir / 'X_test.csv'
    if X_test_path.exists():
        X_test = pd.read_csv(X_test_path)


    y_train_path = saved_dir / 'y_train.csv'
    if y_train_path.exists():
        y_train = pd.read_csv(y_train_path)

    y_test_path = saved_dir / 'y_test.csv'
    if y_test_path.exists():
        y_test = pd.read_csv(y_test_path)

    df = train_scikit_learn_model(X_train, X_test, y_train, y_test, 'lotto_prediction_model.pkl') # call train_scikit_learn_model
    
    # Convert DataFrame to JSON
    response = {
        'numbers': df['Number'].tolist(),
        'probabilities': df['Probability'].tolist()
    }
    
    return jsonify(response)

def training_model_lstm(lotto_id, to_draw_number, version):
    
    table_name = get_table_name(lotto_id)   
    X_new, top_hit_numbers, metrics, feature_importance = get_prediction_from_db(lotto_id, to_draw_number, version, TrainingType.LSTM.value)

    if X_new is None:    
        X_train, X_test, y_train, y_test = preprocess_data(table_name, lotto_id, to_draw_number)
        
        if X_train is None or y_train is None or X_test is None or y_test is None:
            return jsonify({'error': 'Data preprocessing failed.'}), 500
         
        X_new, top_hit_numbers = training_LSTM_model(
            X_train, 
            X_test,
            y_train, 
            y_test,
            lookback_window=100, 
            epochs=5
        )

        save_prediction_to_db(lotto_id, to_draw_number, version, X_new, 
                              top_hit_numbers, 
                              feature_importance, metrics,
                              TrainingType.LSTM.value)
        
    top_hit_numbers = [to_py(x) for x in top_hit_numbers] if top_hit_numbers is not None else []
    return X_new, top_hit_numbers



@app.route('/api/lstm_predict_next_draw', methods=['GET'])
def train_LSTM_model():
    lotto_id = int(request.args.get('lotto_name', 1))
    to_draw_number = int(request.args.get('drawNumber', 1))
    version = 1   # ← change when retraining logic changes
    num_range = get_lotto_number_range(lotto_name=lotto_id)

    X_new, top_hit_numbers = training_model_lstm(lotto_id, to_draw_number, version)
    
    # save the result to Plot image
    img_base64 = plot(X_new, num_range, width=10, height=3)
    img_base64_2 = plot_seaborn(X_new, num_range, width=10, height=3)
    
    # Send the base64 image as JSON
    return jsonify({'numbers':  top_hit_numbers, 'image': img_base64, 'image2': img_base64_2})
        


@app.route('/api/lotto/allNumbers', methods=['GET'])
@require_access_token       
def get_data_4():
    lotto_name = int(request.args.get('lotto_name', 1))
    number_range = get_lotto_number_range(lotto_name)

    page_size = int(request.args.get('page_size', 10))
    page_number = int(request.args.get('page_number', 1))
    drawNumber = int(request.args.get('drawNumber', 1))

    if drawNumber == 1:
        drawNumber = get_target_draw_number(lotto_name)
    start_index = (page_number - 1) * page_size

    return retrieve_data(lotto_name, page_size, number_range, start_index, drawNumber)
            


@app.route('/api/lotto/predict', methods=['GET'])
def get_data_5():
    lotto_name = int(request.args.get('lotto_name', 1))
    number_range = get_lotto_number_range(lotto_name)
    drawNumber = int(request.args.get('drawNumber', 1))
    page_size = int(request.args.get('page_size', 10))
    start_index = 0
    data = retrieve_data(lotto_name, page_size, number_range, start_index, drawNumber)
    json_obj = data.get_json()
    jdata = json_obj['data']
    return jdata, 200


@app.route('/api/openai', methods=['GET'])
def get_from_openai():
    # below will call openai web api
    # response_string = get_openai_response()

    # return simply strings

    return get_string_response()


def getNumberFrequency_2(alist):

    json_obj = alist.get_json()
    jdata = json_obj['data']
    
    # Oldest -> newest
    sorted_list = sorted(
        jdata,
        key=lambda x: x['DrawNumber']
    )

    number_stats = {}

    for da in sorted_list:

        for d in da['Numbers']:
            number = d['Value']

            # If this number has not been seen yet
            if number not in number_stats:
                number_stats[number] = 0

            # Increase frequency if the number was hit
            if d['IsHit']:
                number_stats[number] += 1

            # Frequency as of THIS draw
            d['Frequency'] = number_stats[number]

    # Return newest -> oldest
    return sorted(
        sorted_list,
        key=lambda x: x['DrawNumber'],
        reverse=True
    )
    
def getNumberFrequency(alist):
    
    sorted_list = sorted(
        alist,
        key=lambda x: x.LottoType.DrawNumber
    )
    number_stats = {}

    for d in sorted_list:
        number = d.Value #d['Value']

        # If this number has not been seen yet
        if number not in number_stats:
            number_stats[number] = 0

        # Increase frequency if the number was hit
        if d.IsHit:
            number_stats[number] += 1

        # Frequency as of THIS draw
        d.Frequency = number_stats[number]
    # Return newest -> oldest
    return sorted(
        sorted_list,
        key=lambda x: x.LottoType.DrawNumber,
        reverse=True
    )
        

   

def getNumberOfAppearing(alist):
    
    appearing_stats = {}
    for da in alist:
        for d in da:
            number = d['Value']
            if number not in appearing_stats:
                appearing_stats[number] = 0
                
            appearing_stats[number] += 1
            d['NumberOfAppearing'] = appearing_stats[number] 
                
    return [arr for arr in alist if arr]

@app.route('/api/lotto/potential_draws', methods=['POST'])
def potential_draws():
    lotto_name = int(request.args.get('lotto_name', 1))
    number_range = get_lotto_number_range(lotto_name)
    page_size = int(request.args.get('page_size', 10))
    drawNumber = int(request.args.get('drawNumber', 1))

    if drawNumber == 1:
        drawNumber = get_target_draw_number(lotto_name)

    start_index = 0

    draws = retrieve_data(
        lotto_name, page_size, number_range, start_index, drawNumber
    )
    
    columns = int(request.args.get('columns', 6))
    
    json_obj = draws.get_json()
    jdata = json_obj['data']
    potential_draws = PotentialDraws(jdata, columns, page_size)
    
    data = potential_draws.next_potential_draws()

    return getNumberOfAppearing(data)

def canMatching(lotto_name, draw_number):
    return (draw_number + 1 <= get_last_draw(lotto_name))

@app.route('/api/lotto/matching_target_draw', methods=['POST'])
def matching_target_draw():  
    
    data = request.get_json()

    lotto_name = int(data.get('lotto_name', 1))
    draw_number = int(data.get('draw_number', 1))
    num_matches = int(data.get('num_matches', 3))
    tickets = data.get('tickets', [])
    
    canMatch = canMatching(lotto_name, draw_number)
    if(canMatch):
        target_draw = get_target_draw(lotto_name, draw_number + 1)        
    

    if (not canMatch):
        return jsonify({'matching_results': [], 'canMatch': canMatch})

    #number_range = get_lotto_number_range(lotto_name)
    
    
    matched = search_matching_tickets(tickets, num_matches, target_draw)
    
    # process result
    return jsonify({'matching_results': matched, 'canMatch': canMatch})
    
    

def search_matching_tickets(tickets, num_matches, target_draw):
    results = []
    target_set = set(target_draw)

    for ticket in tickets:
        matched = set(ticket) & target_set

        if len(matched) >= num_matches:
            results.append({
                "ticket":  " ".join(f"{n:02d}" for n in ticket),
                "matches": len(matched),
                "matched_numbers": " ".join(f"{n:02d}" for n in sorted(matched))
            })
    
    return {"target_draw": " ".join(f"{n:02d}" for n in target_draw), "matches": results}


@app.route('/api/lotto/potential_numbers', methods=['POST'])
def potential_numbers():
    lotto_name = int(request.args.get('lotto_name', 1))
    number_range = get_lotto_number_range(lotto_name)
    page_size = int(request.args.get('page_size', 10))
    drawNumber = int(request.args.get('drawNumber', 1))
    target_rows = int(request.args.get('targetRows', 1))

    if drawNumber == 1:
        drawNumber = get_target_draw_number(lotto_name)
        
    target_draw = []
    canMatch = canMatching(lotto_name, drawNumber)
    if(canMatch):
        target_draw = get_target_draw(lotto_name, drawNumber + 1)   
        

    #total_page_size = 200
    start_index = 0

    draws = retrieve_data(
        lotto_name, page_size, number_range, start_index, drawNumber
    )

    json_obj = draws.get_json()
    numbers = json_obj['data']
    
    # Decode the byte string to a regular string
    """   json_str = result.data.decode('utf-8')

    # Parse the JSON string
    parsed_data = json.loads(json_str)

    # Access the 'data' key, which contains an array
    numbers = parsed_data['data'] """
    
    columns = int(request.args.get('columns', 6))

    potential_draws = PotentialDraws(numbers, columns, page_size, target_rows)

    po_numbers = potential_draws.collect_potential_numbers()
    
    if target_draw:
        data = {"target_draw": " ".join(f"{n:02d}" for n in target_draw), "po_numbers": po_numbers, "canMatch": canMatch}
    else:
        data = {"target_draw": target_draw, "po_numbers": po_numbers, "canMatch": canMatch}
    
    return  jsonify(data)


@app.route('/api/lotto/lottoDraws', methods=['GET'])
def get_data_7():
    lotto_name = int(request.args.get('lotto_name', 1))
    number_range = get_lotto_number_range(lotto_name)
    page_size = int(request.args.get('page_size', 10))
    page_number = int(request.args.get('page_number', 1))
    drawNumber = int(request.args.get('drawNumber', 1))

    if drawNumber == 1:
        drawNumber = get_target_draw_number(lotto_name)

    # Calculate the start and end indices for the current page
    start_index = (page_number - 1) * page_size
    data = retrieve_data(lotto_name, page_size, number_range, start_index, drawNumber)
 
    return data

@app.route('/api/lotto/pastDraws', methods=['GET'])
def get_data_8():
    lotto_name = int(request.args.get('lotto_name', 1))
    number_range = get_lotto_number_range(lotto_name)
    page_size = int(request.args.get('page_size', 10))
    page_number = int(request.args.get('page_number', 1))
    drawNumber = int(request.args.get('drawNumber', 1))

    if drawNumber == 1:
        drawNumber = get_target_draw_number(lotto_name)

    # Calculate the start and end indices for the current page
    start_index = (page_number - 1) * page_size
    data = get_past_draws(lotto_name, page_size, number_range, start_index, drawNumber)
    
    rows = []
    
    for row in data:
        arr = []
        if (lotto_name == 3):
            arr = [row.Number1,row.Number2,row.Number3,row.Number4,row.Number5,row.Number6,row.Number7,row.Bonus]
        else:
            arr = [row.Number1,row.Number2,row.Number3,row.Number4,row.Number5,row.Number6, row.Bonus]
        rows.append([row.DrawNumber, row.DrawDate.strftime('%Y-%m-%d'), categorize_numbers(lotto_name, arr)])
    return rows




@app.route('/api/lotto/numberDraws', methods=['GET'])
def get_data_9():
    lotto_name = int(request.args.get('lotto_name', 1))
    number_range = get_lotto_number_range(lotto_name)
    page_size = int(request.args.get('page_size', 10))
    page_number = int(request.args.get('page_number', 1))
    drawNumber = int(request.args.get('drawNumber', 1))
    #print(f'drawNumber = {drawNumber}')
    if drawNumber == 1:
        drawNumber = get_target_draw_number(lotto_name)

    # Calculate the start and end indices for the current page
    start_index = (page_number - 1) * page_size
    return retrieve_data(lotto_name, page_size, number_range, start_index, drawNumber)


def get_lotto_number_range(lotto_name):
    if lotto_name in [1, 2, 4]:
        return 49
    elif lotto_name == 3:
        return 52

    else:
        return 7  # for DailyGrand_GrandNumber


@app.route('/api/lotto/getCurrentDrawNumber', methods=['GET'])
def get_current_draw_number():
    lotto_name = int(request.args.get('lotto_name', 1))
    da = get_target_draw_number(lotto_name)

    return jsonify({'drawNumber': da})


# testing

@app.route('/api/AiAnalysis', methods=['GET'])
def ai_analysis():
    lotto_name = int(request.args.get('lotto_name', 1))
    to_draw_number = int(request.args.get('drawNumber', 1)) 
    analyze = request.args.get('analyze', 'false').lower() == 'true'
    sliderMin = request.args.get('sliderMin', 1)
    sliderMax = request.args.get('sliderMax', 4)
    ai_model = request.args.get('aiModel', 'deepseek_chat')
    max_tokens = int(request.args.get('maxTokens', 100))
    count = int(request.args.get('count', 1))
    page_size = int(request.args.get('page_size', 10))
    start_draw_number = to_draw_number - page_size
    
    hot, cold, neutral = get_lotto_data(lotto_name, start_draw_number, to_draw_number)
    
    result = generate_multiple_draws(lotto_name, hot, cold, neutral, count, sliderMin, sliderMax)
    
    generated_draws = getNumberOfAppearing(result)
       
    ai_generated_draws = None
    if analyze:
        ai_generated_draws = ask_model_to_analyze_draws(lotto_name, hot, cold, neutral, generated_draws, ai_model, max_tokens)
        
    return [hot, cold, neutral, generated_draws, ai_generated_draws]


@app.route('/api/generate-image', methods=['POST'])
def generateAiImage():
    data = request.get_json()
    
    try:
        #prompt = data.get("prompt") if data['prompt'] != '' else None or "Xi Jinping fighting with Trump"
        prompt = data.get("prompt") if data['prompt'] != '' else None 
        if prompt is None:
            raise ValueError ("You need to provide description")
        
        res = create_openai_image(prompt)
        data = res.get_json() 
        return data["image_url"]
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500


############
#  AI Assistant API
############



@app.get("/api/health")
def health():
    return {"status": "ok", "service": "lottotry-ai-backend"}


def retrieve_data(lotto_name, page_size, number_range, start_index, drawNumber):
    if not (
        data := (
            Numbers.query.join(LottoType, LottoType.Id == Numbers.LottoTypeId) 
            .filter(
                LottoType.LottoName == lotto_name, LottoType.DrawNumber <= drawNumber
            )
            .options(joinedload(Numbers.LottoType))
            .order_by(desc(LottoType.DrawNumber))
            .limit(page_size * number_range)
            .offset(start_index)
            .all()
        )
    ):
        return jsonify({'data': []})

    numbers_dict = {}
    drawNumber_dict = {}
    drawDate_dict = {}

    data = getNumberFrequency(data)
    for number in data:
        if number.LottoType.DrawNumber not in numbers_dict:
            numbers_dict[number.LottoType.DrawNumber] = []
        numbers_dict[number.LottoType.DrawNumber].append(
            {
                'Value': number.Value,
                'Distance': number.Distance,
                'IsHit': number.IsHit,
                'NumberofDrawsWhenHit': number.NumberofDrawsWhenHit,  # The line ` 'IsBonusNumber':
                'IsBonusNumber': number.IsBonusNumber,
                'TotalHits': number.TotalHits,
                'Probability': number.Probability,
                'NumberOfAppearing': number.NumberofAppearing,
                'Frequency': number.Frequency,
            }
        )
        if len(numbers_dict[number.LottoType.DrawNumber]) == number_range:
            if number.LottoType.DrawNumber not in drawNumber_dict:
                drawNumber_dict[number.LottoType.DrawNumber] = []
            drawNumber_dict[number.LottoType.DrawNumber] = number.LottoType.DrawNumber

            if number.LottoType.DrawNumber not in drawDate_dict:
                drawDate_dict[number.LottoType.DrawNumber] = []
            drawDate_dict[number.LottoType.DrawNumber] = number.LottoType.DrawDate

    result_list = []

    for key, value_ in drawNumber_dict.items():
        value = drawNumber_dict.get(key)
        if value is None:
            break
        result_list.append(
            {
                'DrawNumber': value_,
                'DrawDate': drawDate_dict[key].strftime('%Y-%m-%d'),
                'Numbers': numbers_dict[key],
            }
        )

    sorted_list = sorted(result_list, key=lambda x: x['DrawNumber'], reverse=True)
    sorted_result_list = [
        {
            'DrawNumber': entry['DrawNumber'],
            'DrawDate': entry['DrawDate'],
            'Numbers': sorted(
                entry['Numbers'], key=lambda x: x['Value'], reverse=False
            ),
        }
        for entry in sorted_list
    ]

    return jsonify({'data': sorted_result_list})


def get_past_draws(lotto_name, page_size, number_range, start_index, drawNumber) -> Response:
    
    Table_Mapping = {
        1: BC49,
        2: Lotto649,
        3: LottoMax,
        4: DailyGrand,
        5: DailyGrand_GrandNumber,
    }
    
    # Validate lotto_name
    if lotto_name not in Table_Mapping:
        return jsonify({'message': 'Invalid lotto name'})

    # Get the model class
    model = Table_Mapping[lotto_name]
    
    if not (
        data := (
            model.query
            .filter(
                model.DrawNumber <= drawNumber
            )
            .order_by(desc(model.DrawNumber))
            .limit(page_size * number_range)
            .offset(start_index)
            .all()
        )
    ):
        return jsonify({'message': 'No data found'})
    
    
    return data #jsonify({'data': data})


def get_target_draw(lotto_name, drawNumber) -> Response:
    
    Table_Mapping = {
        1: BC49,
        2: Lotto649,
        3: LottoMax,
        4: DailyGrand,
        5: DailyGrand_GrandNumber,
    }
    
    Column_Mapping = {
        1: 6,
        2: 6,
        3: 7,
        4: 5,
        5: 1,
    }
    
    # Validate lotto_name
    if lotto_name not in Table_Mapping:
        return jsonify({'message': 'Invalid lotto name'})

    # Get the model class
    model = Table_Mapping[lotto_name]
    number_range = Column_Mapping[lotto_name]
    
    number_columns = [
        getattr(model, f"Number{i}")
        for i in range(1, number_range + 1)
    ]
    if not (
        data := (
                model.query
                .with_entities(*number_columns)
                .filter(model.DrawNumber == drawNumber)
                .all()
            )
    ):
        return jsonify({'message': 'No data found'})
    
    
    return data[0] #jsonify({'data': data[0]})

def get_last_draw(lotto_name) -> int:
    
    Table_Mapping = {
        1: BC49,
        2: Lotto649,
        3: LottoMax,
        4: DailyGrand,
        5: DailyGrand_GrandNumber,
    }
        
    # Validate lotto_name
    if lotto_name not in Table_Mapping:
        return 0

    # Get the model class
    model = Table_Mapping[lotto_name]
    return (
        data.DrawNumber
        if (
            data := (
                model.query
                .order_by(model.DrawNumber.desc())
                .first()
            )
        )
        else 0
    )



def get_draws(lotto_name, start_draw, target_draw) -> Response:
    
    Table_Mapping = {
        1: BC49,
        2: Lotto649,
        3: LottoMax,
        4: DailyGrand,
        5: DailyGrand_GrandNumber,
    }
    
    # Validate lotto_name
    if lotto_name not in Table_Mapping:
        return jsonify({'message': 'Invalid lotto name'})

    # Get the model class
    model = Table_Mapping[lotto_name]
    
    if not (
        data := (
            model.query
            .filter(
                model.DrawNumber >= start_draw,
                model.DrawNumber <= target_draw
            )
        )
    ):
        return jsonify({'message': 'No data found'})
    
    
    return data #jsonify({'data': data})


    
from typing import cast
from sqlalchemy.orm.attributes import InstrumentedAttribute
def get_target_draw_number(lotto_name):
    last_draw = (
        LottoType.query.join(
            Numbers, Numbers.LottoTypeId == LottoType.Id
        )  # Adjust the join condition based on your actual model
        .filter(LottoType.LottoName == lotto_name)
        .options(
            joinedload(cast(InstrumentedAttribute, LottoType.numbers))
       )  
       
       # Adjust based on your actual relationships
        .order_by(desc(LottoType.DrawNumber))
        .first_or_404()
    )
    return last_draw.DrawNumber


if __name__ == '__main__':
    app.run(debug=app.config['DEBUG'], host=app.config['HOST'], port=app.config['PORT'])
    #app.run(debug=False, host='ep.lottotry.com', port=5001)
    #app.run(debug=True, host='0.0.0.0', port=5001)
