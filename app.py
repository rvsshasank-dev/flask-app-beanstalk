"""
Production Flask Application with Complete Observability
- Distributed Tracing with OpenTelemetry
- Prometheus Metrics
- Structured Logging with JSON
- AWS X-Ray Integration
"""

from flask import Flask, request, jsonify, render_template_string
import os
import sys
import time
import logging
import json
from datetime import datetime
from functools import wraps
import random

# OpenTelemetry imports for tracing
from opentelemetry import trace, metrics
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader, ConsoleMetricExporter
from opentelemetry.instrumentation.flask import FlaskInstrumentor
from opentelemetry.instrumentation.requests import RequestsInstrumentor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource

# Prometheus metrics
from prometheus_client import Counter, Histogram, Gauge, generate_latest, REGISTRY
from prometheus_flask_exporter import PrometheusMetrics

# AWS X-Ray (optional)
try:
    from aws_xray_sdk.core import xray_recorder, patch_all
    from aws_xray_sdk.ext.flask.middleware import XRayMiddleware
    XRAY_AVAILABLE = True
except ImportError:
    XRAY_AVAILABLE = False

# Structured logging
from pythonjsonlogger import jsonlogger

# Database simulation (replace with real DB)
import sqlite3
from contextlib import contextmanager

# Initialize Flask app
application = Flask(__name__)
application.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key')

# ============================================================================
# LOGGING CONFIGURATION
# ============================================================================

class CustomJsonFormatter(jsonlogger.JsonFormatter):
    """Custom JSON formatter with additional fields"""
    def add_fields(self, log_record, record, message_dict):
        super(CustomJsonFormatter, self).add_fields(log_record, record, message_dict)
        log_record['timestamp'] = datetime.utcnow().isoformat()
        log_record['level'] = record.levelname
        log_record['environment'] = os.environ.get('ENVIRONMENT', 'development')
        log_record['service'] = 'flask-observability-app'
        if hasattr(record, 'trace_id'):
            log_record['trace_id'] = record.trace_id
        if hasattr(record, 'span_id'):
            log_record['span_id'] = record.span_id

# Configure structured logging
def setup_logging():
    log_handler = logging.StreamHandler(sys.stdout)
    formatter = CustomJsonFormatter(
        '%(timestamp)s %(level)s %(name)s %(message)s'
    )
    log_handler.setFormatter(formatter)
    
    root_logger = logging.getLogger()
    root_logger.addHandler(log_handler)
    root_logger.setLevel(logging.INFO)
    
    # Reduce noise from libraries
    logging.getLogger('werkzeug').setLevel(logging.WARNING)
    logging.getLogger('urllib3').setLevel(logging.WARNING)

setup_logging()
logger = logging.getLogger(__name__)

# ============================================================================
# TRACING CONFIGURATION (OpenTelemetry)
# ============================================================================

def setup_tracing():
    """Configure OpenTelemetry tracing"""
    # Create resource with service information
    resource = Resource.create({
        "service.name": "flask-observability-app",
        "service.version": "1.0.0",
        "deployment.environment": os.environ.get('ENVIRONMENT', 'development')
    })
    
    # Setup tracer provider
    tracer_provider = TracerProvider(resource=resource)
    
    # Export to console (replace with OTLP for production)
    console_exporter = ConsoleSpanExporter()
    tracer_provider.add_span_processor(BatchSpanProcessor(console_exporter))
    
    # Optionally export to OTLP collector (Jaeger, Tempo, etc.)
    otlp_endpoint = os.environ.get('OTLP_ENDPOINT')
    if otlp_endpoint:
        otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
        tracer_provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
    
    trace.set_tracer_provider(tracer_provider)
    
    # Instrument Flask automatically
    FlaskInstrumentor().instrument_app(application)
    RequestsInstrumentor().instrument()
    
    logger.info("OpenTelemetry tracing initialized")

setup_tracing()
tracer = trace.get_tracer(__name__)

# ============================================================================
# AWS X-RAY CONFIGURATION (Optional)
# ============================================================================

if XRAY_AVAILABLE and os.environ.get('ENABLE_XRAY', 'false').lower() == 'true':
    xray_recorder.configure(service='flask-observability-app')
    XRayMiddleware(application, xray_recorder)
    patch_all()
    logger.info("AWS X-Ray initialized")

# ============================================================================
# PROMETHEUS METRICS
# ============================================================================

# Initialize Prometheus metrics
metrics_exporter = PrometheusMetrics(application)

# Custom metrics
request_count = Counter(
    'app_requests_total',
    'Total number of requests',
    ['method', 'endpoint', 'status']
)

request_duration = Histogram(
    'app_request_duration_seconds',
    'Request duration in seconds',
    ['method', 'endpoint']
)

active_users = Gauge(
    'app_active_users',
    'Number of active users'
)

db_connection_pool = Gauge(
    'app_db_connections',
    'Database connection pool size',
    ['state']
)

business_metrics = Counter(
    'app_business_events_total',
    'Business events counter',
    ['event_type']
)

error_count = Counter(
    'app_errors_total',
    'Total number of errors',
    ['error_type']
)

# ============================================================================
# DATABASE SETUP (SQLite for demo)
# ============================================================================

DATABASE = 'app_database.db'

def init_db():
    """Initialize database"""
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            product TEXT NOT NULL,
            amount REAL NOT NULL,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    conn.commit()
    conn.close()
    logger.info("Database initialized")

@contextmanager
def get_db():
    """Database connection context manager"""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    db_connection_pool.labels(state='active').inc()
    try:
        yield conn
    finally:
        conn.close()
        db_connection_pool.labels(state='active').dec()

init_db()

# ============================================================================
# MIDDLEWARE & DECORATORS
# ============================================================================

@application.before_request
def before_request():
    """Log and track request start"""
    request.start_time = time.time()
    
    # Add trace context to logs
    span = trace.get_current_span()
    if span:
        span_context = span.get_span_context()
        request.trace_id = format(span_context.trace_id, '032x')
        request.span_id = format(span_context.span_id, '016x')
    
    logger.info(
        "Request started",
        extra={
            'method': request.method,
            'path': request.path,
            'remote_addr': request.remote_addr,
            'trace_id': getattr(request, 'trace_id', None),
            'span_id': getattr(request, 'span_id', None)
        }
    )

@application.after_request
def after_request(response):
    """Log and track request completion"""
    if hasattr(request, 'start_time'):
        duration = time.time() - request.start_time
        
        # Record metrics
        request_count.labels(
            method=request.method,
            endpoint=request.endpoint or 'unknown',
            status=response.status_code
        ).inc()
        
        request_duration.labels(
            method=request.method,
            endpoint=request.endpoint or 'unknown'
        ).observe(duration)
        
        logger.info(
            "Request completed",
            extra={
                'method': request.method,
                'path': request.path,
                'status': response.status_code,
                'duration': duration,
                'trace_id': getattr(request, 'trace_id', None),
                'span_id': getattr(request, 'span_id', None)
            }
        )
    
    return response

def trace_function(name=None):
    """Decorator to trace function execution"""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            span_name = name or func.__name__
            with tracer.start_as_current_span(span_name) as span:
                span.set_attribute("function.name", func.__name__)
                try:
                    result = func(*args, **kwargs)
                    span.set_attribute("function.result", "success")
                    return result
                except Exception as e:
                    span.set_attribute("function.result", "error")
                    span.record_exception(e)
                    raise
        return wrapper
    return decorator

# ============================================================================
# API ENDPOINTS
# ============================================================================

@application.route('/')
def index():
    """Home page with observability dashboard"""
    html = '''
    <!DOCTYPE html>
    <html>
    <head>
        <title>Flask Observability App</title>
        <style>
            body { font-family: Arial, sans-serif; margin: 40px; background: #f5f5f5; }
            .container { max-width: 1200px; margin: 0 auto; background: white; padding: 30px; border-radius: 10px; }
            h1 { color: #333; }
            .endpoints { margin-top: 30px; }
            .endpoint { background: #f9f9f9; padding: 15px; margin: 10px 0; border-left: 4px solid #4CAF50; }
            .endpoint code { background: #e8e8e8; padding: 5px; border-radius: 3px; }
            .section { margin: 30px 0; }
            button { background: #4CAF50; color: white; padding: 10px 20px; border: none; cursor: pointer; border-radius: 5px; margin: 5px; }
            button:hover { background: #45a049; }
            pre { background: #f4f4f4; padding: 15px; border-radius: 5px; overflow-x: auto; }
        </style>
    </head>
    <body>
        <div class="container">
            <h1>🔍 Flask Observability Application</h1>
            <p>Production-ready app with tracing, metrics, and logging</p>
            
            <div class="section">
                <h2>📊 Observability Endpoints</h2>
                <div class="endpoints">
                    <div class="endpoint">
                        <strong>Prometheus Metrics:</strong> <code>GET /metrics</code>
                        <p>Raw Prometheus metrics for scraping</p>
                    </div>
                    <div class="endpoint">
                        <strong>Health Check:</strong> <code>GET /health</code>
                        <p>Application health status</p>
                    </div>
                    <div class="endpoint">
                        <strong>Readiness Check:</strong> <code>GET /ready</code>
                        <p>Check if app is ready to serve traffic</p>
                    </div>
                </div>
            </div>
            
            <div class="section">
                <h2>🚀 API Endpoints (Try Them!)</h2>
                <div class="endpoints">
                    <div class="endpoint">
                        <strong>Create User:</strong> <code>POST /api/users</code>
                        <button onclick="createUser()">Test</button>
                        <pre>{"username": "john_doe", "email": "john@example.com"}</pre>
                    </div>
                    <div class="endpoint">
                        <strong>Get Users:</strong> <code>GET /api/users</code>
                        <button onclick="getUsers()">Test</button>
                    </div>
                    <div class="endpoint">
                        <strong>Create Order:</strong> <code>POST /api/orders</code>
                        <button onclick="createOrder()">Test</button>
                        <pre>{"user_id": 1, "product": "Widget", "amount": 99.99}</pre>
                    </div>
                    <div class="endpoint">
                        <strong>Get Orders:</strong> <code>GET /api/orders</code>
                        <button onclick="getOrders()">Test</button>
                    </div>
                    <div class="endpoint">
                        <strong>Simulate Error:</strong> <code>GET /api/error</code>
                        <button onclick="simulateError()">Test</button>
                    </div>
                    <div class="endpoint">
                        <strong>Slow Operation:</strong> <code>GET /api/slow</code>
                        <button onclick="slowOperation()">Test</button>
                    </div>
                </div>
            </div>
            
            <div id="response" style="margin-top: 20px; padding: 15px; background: #f0f0f0; border-radius: 5px; display: none;">
                <h3>Response:</h3>
                <pre id="responseContent"></pre>
            </div>
        </div>
        
        <script>
            async function makeRequest(url, method = 'GET', body = null) {
                const options = { method };
                if (body) {
                    options.headers = { 'Content-Type': 'application/json' };
                    options.body = JSON.stringify(body);
                }
                const response = await fetch(url, options);
                const data = await response.json();
                document.getElementById('response').style.display = 'block';
                document.getElementById('responseContent').textContent = JSON.stringify(data, null, 2);
            }
            
            function createUser() {
                const username = 'user_' + Math.random().toString(36).substr(2, 9);
                makeRequest('/api/users', 'POST', {
                    username: username,
                    email: username + '@example.com'
                });
            }
            
            function getUsers() {
                makeRequest('/api/users');
            }
            
            function createOrder() {
                makeRequest('/api/orders', 'POST', {
                    user_id: 1,
                    product: 'Product ' + Math.floor(Math.random() * 100),
                    amount: (Math.random() * 100).toFixed(2)
                });
            }
            
            function getOrders() {
                makeRequest('/api/orders');
            }
            
            function simulateError() {
                makeRequest('/api/error');
            }
            
            function slowOperation() {
                makeRequest('/api/slow');
            }
        </script>
    </body>
    </html>
    '''
    return render_template_string(html)

@application.route('/health')
def health():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.utcnow().isoformat(),
        'service': 'flask-observability-app'
    }), 200

@application.route('/ready')
def ready():
    """Readiness check endpoint"""
    # Check database connectivity
    try:
        with get_db() as conn:
            conn.execute('SELECT 1')
        db_status = 'connected'
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return jsonify({
            'status': 'not_ready',
            'database': 'disconnected',
            'error': str(e)
        }), 503
    
    return jsonify({
        'status': 'ready',
        'database': db_status,
        'timestamp': datetime.utcnow().isoformat()
    }), 200

@application.route('/metrics')
def metrics():
    """Prometheus metrics endpoint"""
    return generate_latest(REGISTRY), 200, {'Content-Type': 'text/plain; charset=utf-8'}

# ============================================================================
# BUSINESS API ENDPOINTS
# ============================================================================

@application.route('/api/users', methods=['GET'])
@trace_function('get_users')
def get_users():
    """Get all users"""
    with tracer.start_as_current_span("database_query_users"):
        with get_db() as conn:
            cursor = conn.execute('SELECT * FROM users ORDER BY created_at DESC LIMIT 100')
            users = [dict(row) for row in cursor.fetchall()]
    
    logger.info(f"Retrieved {len(users)} users")
    return jsonify({'users': users, 'count': len(users)}), 200

@application.route('/api/users', methods=['POST'])
@trace_function('create_user')
def create_user():
    """Create a new user"""
    data = request.get_json()
    
    if not data or 'username' not in data or 'email' not in data:
        error_count.labels(error_type='validation_error').inc()
        return jsonify({'error': 'username and email are required'}), 400
    
    with tracer.start_as_current_span("database_insert_user") as span:
        span.set_attribute("user.username", data['username'])
        
        try:
            with get_db() as conn:
                cursor = conn.execute(
                    'INSERT INTO users (username, email) VALUES (?, ?)',
                    (data['username'], data['email'])
                )
                conn.commit()
                user_id = cursor.lastrowid
            
            business_metrics.labels(event_type='user_created').inc()
            logger.info(f"User created: {data['username']}", extra={'user_id': user_id})
            
            return jsonify({
                'message': 'User created successfully',
                'user_id': user_id,
                'username': data['username']
            }), 201
        
        except sqlite3.IntegrityError:
            error_count.labels(error_type='duplicate_user').inc()
            logger.warning(f"Duplicate user attempt: {data['username']}")
            return jsonify({'error': 'User already exists'}), 409

@application.route('/api/orders', methods=['GET'])
@trace_function('get_orders')
def get_orders():
    """Get all orders"""
    with tracer.start_as_current_span("database_query_orders"):
        with get_db() as conn:
            cursor = conn.execute('''
                SELECT o.*, u.username 
                FROM orders o
                LEFT JOIN users u ON o.user_id = u.id
                ORDER BY o.created_at DESC LIMIT 100
            ''')
            orders = [dict(row) for row in cursor.fetchall()]
    
    logger.info(f"Retrieved {len(orders)} orders")
    return jsonify({'orders': orders, 'count': len(orders)}), 200

@application.route('/api/orders', methods=['POST'])
@trace_function('create_order')
def create_order():
    """Create a new order"""
    data = request.get_json()
    
    if not data or 'user_id' not in data or 'product' not in data or 'amount' not in data:
        error_count.labels(error_type='validation_error').inc()
        return jsonify({'error': 'user_id, product, and amount are required'}), 400
    
    with tracer.start_as_current_span("database_insert_order") as span:
        span.set_attribute("order.product", data['product'])
        span.set_attribute("order.amount", data['amount'])
        
        try:
            with get_db() as conn:
                cursor = conn.execute(
                    'INSERT INTO orders (user_id, product, amount, status) VALUES (?, ?, ?, ?)',
                    (data['user_id'], data['product'], data['amount'], 'pending')
                )
                conn.commit()
                order_id = cursor.lastrowid
            
            business_metrics.labels(event_type='order_created').inc()
            logger.info(
                f"Order created: {data['product']}",
                extra={'order_id': order_id, 'amount': data['amount']}
            )
            
            return jsonify({
                'message': 'Order created successfully',
                'order_id': order_id
            }), 201
        
        except Exception as e:
            error_count.labels(error_type='database_error').inc()
            logger.error(f"Error creating order: {e}")
            return jsonify({'error': 'Failed to create order'}), 500

@application.route('/api/error')
def simulate_error():
    """Simulate an error for testing"""
    error_count.labels(error_type='simulated_error').inc()
    logger.error("Simulated error endpoint called")
    raise Exception("This is a simulated error for testing")

@application.route('/api/slow')
@trace_function('slow_operation')
def slow_operation():
    """Simulate a slow operation"""
    with tracer.start_as_current_span("artificial_delay"):
        delay = random.uniform(1, 3)
        time.sleep(delay)
    
    logger.info(f"Slow operation completed after {delay:.2f}s")
    return jsonify({
        'message': 'Operation completed',
        'delay_seconds': delay
    }), 200

# ============================================================================
# ERROR HANDLERS
# ============================================================================

@application.errorhandler(404)
def not_found(error):
    error_count.labels(error_type='not_found').inc()
    return jsonify({'error': 'Not found'}), 404

@application.errorhandler(500)
def internal_error(error):
    error_count.labels(error_type='internal_server_error').inc()
    logger.error(f"Internal server error: {str(error)}")
    return jsonify({'error': 'Internal server error'}), 500

@application.errorhandler(Exception)
def handle_exception(e):
    error_count.labels(error_type=type(e).__name__).inc()
    logger.exception(f"Unhandled exception: {str(e)}")
    return jsonify({'error': str(e)}), 500

# ============================================================================
# APPLICATION STARTUP
# ============================================================================

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    logger.info(f"Starting application on port {port}")
    application.run(host='0.0.0.0', port=port, debug=False)