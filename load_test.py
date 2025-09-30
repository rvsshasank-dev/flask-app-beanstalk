#!/usr/bin/env python3
"""
Load Testing Script for Flask Observability App
Generates realistic traffic patterns to test observability features
"""

import requests
import random
import time
import threading
import argparse
from datetime import datetime
from typing import List
import json

class LoadTester:
    def __init__(self, base_url: str, num_threads: int = 10, duration: int = 60):
        self.base_url = base_url.rstrip('/')
        self.num_threads = num_threads
        self.duration = duration
        self.session = requests.Session()
        self.results = {
            'successful': 0,
            'failed': 0,
            'total_time': 0,
            'errors': []
        }
        self.lock = threading.Lock()
        self.running = True
        
    def create_user(self):
        """Create a random user"""
        username = f"user_{random.randint(1000, 9999)}"
        data = {
            "username": username,
            "email": f"{username}@example.com"
        }
        
        try:
            start = time.time()
            response = self.session.post(
                f"{self.base_url}/api/users",
                json=data,
                timeout=10
            )
            elapsed = time.time() - start
            
            with self.lock:
                if response.status_code in [200, 201]:
                    self.results['successful'] += 1
                else:
                    self.results['failed'] += 1
                    self.results['errors'].append({
                        'endpoint': '/api/users',
                        'status': response.status_code,
                        'error': response.text
                    })
                self.results['total_time'] += elapsed
            
            return response.status_code == 201
        except Exception as e:
            with self.lock:
                self.results['failed'] += 1
                self.results['errors'].append({
                    'endpoint': '/api/users',
                    'error': str(e)
                })
            return False
    
    def get_users(self):
        """Get list of users"""
        try:
            start = time.time()
            response = self.session.get(
                f"{self.base_url}/api/users",
                timeout=10
            )
            elapsed = time.time() - start
            
            with self.lock:
                if response.status_code == 200:
                    self.results['successful'] += 1
                else:
                    self.results['failed'] += 1
                self.results['total_time'] += elapsed
            
            return response.status_code == 200
        except Exception as e:
            with self.lock:
                self.results['failed'] += 1
                self.results['errors'].append({
                    'endpoint': '/api/users',
                    'error': str(e)
                })
            return False
    
    def create_order(self):
        """Create a random order"""
        data = {
            "user_id": random.randint(1, 10),
            "product": f"Product_{random.randint(1, 100)}",
            "amount": round(random.uniform(10, 500), 2)
        }
        
        try:
            start = time.time()
            response = self.session.post(
                f"{self.base_url}/api/orders",
                json=data,
                timeout=10
            )
            elapsed = time.time() - start
            
            with self.lock:
                if response.status_code in [200, 201]:
                    self.results['successful'] += 1
                else:
                    self.results['failed'] += 1
                self.results['total_time'] += elapsed
            
            return response.status_code == 201
        except Exception as e:
            with self.lock:
                self.results['failed'] += 1
                self.results['errors'].append({
                    'endpoint': '/api/orders',
                    'error': str(e)
                })
            return False
    
    def get_orders(self):
        """Get list of orders"""
        try:
            start = time.time()
            response = self.session.get(
                f"{self.base_url}/api/orders",
                timeout=10
            )
            elapsed = time.time() - start
            
            with self.lock:
                if response.status_code == 200:
                    self.results['successful'] += 1
                else:
                    self.results['failed'] += 1
                self.results['total_time'] += elapsed
            
            return response.status_code == 200
        except Exception as e:
            with self.lock:
                self.results['failed'] += 1
            return False
    
    def simulate_error(self):
        """Trigger error endpoint"""
        try:
            response = self.session.get(
                f"{self.base_url}/api/error",
                timeout=10
            )
            # Expected to fail
            with self.lock:
                self.results['failed'] += 1
        except:
            with self.lock:
                self.results['failed'] += 1
    
    def slow_operation(self):
        """Trigger slow endpoint"""
        try:
            start = time.time()
            response = self.session.get(
                f"{self.base_url}/api/slow",
                timeout=15
            )
            elapsed = time.time() - start
            
            with self.lock:
                if response.status_code == 200:
                    self.results['successful'] += 1
                else:
                    self.results['failed'] += 1
                self.results['total_time'] += elapsed
        except Exception as e:
            with self.lock:
                self.results['failed'] += 1
    
    def worker(self):
        """Worker thread that generates mixed traffic"""
        start_time = time.time()
        
        while self.running and (time.time() - start_time) < self.duration:
            # Weighted random choice of operations
            operation = random.choices(
                [
                    self.get_users,
                    self.create_user,
                    self.get_orders,
                    self.create_order,
                    self.slow_operation,
                    self.simulate_error
                ],
                weights=[30, 20, 25, 20, 3, 2]  # Realistic traffic pattern
            )[0]
            
            operation()
            
            # Random sleep to simulate real user behavior
            time.sleep(random.uniform(0.1, 1.0))
    
    def run(self):
        """Start load test"""
        print(f"🚀 Starting load test...")
        print(f"   URL: {self.base_url}")
        print(f"   Threads: {self.num_threads}")
        print(f"   Duration: {self.duration}s")
        print()
        
        # Check if app is accessible
        try:
            response = self.session.get(f"{self.base_url}/health", timeout=5)
            if response.status_code != 200:
                print(f"❌ Application health check failed: {response.status_code}")
                return
            print("✅ Application is healthy")
        except Exception as e:
            print(f"❌ Cannot reach application: {e}")
            return
        
        # Create some initial test data
        print("📝 Creating initial test data...")
        for i in range(5):
            self.create_user()
        
        print(f"✅ Initial data created\n")
        
        # Start worker threads
        threads = []
        start_time = time.time()
        
        for i in range(self.num_threads):
            thread = threading.Thread(target=self.worker)
            thread.daemon = True
            thread.start()
            threads.append(thread)
        
        # Progress monitoring
        try:
            while any(t.is_alive() for t in threads):
                time.sleep(5)
                elapsed = time.time() - start_time
                total_requests = self.results['successful'] + self.results['failed']
                rps = total_requests / elapsed if elapsed > 0 else 0
                
                print(f"⏱️  Progress: {int(elapsed)}s / {self.duration}s | "
                      f"Requests: {total_requests} | "
                      f"RPS: {rps:.2f} | "
                      f"Success: {self.results['successful']} | "
                      f"Failed: {self.results['failed']}")
        except KeyboardInterrupt:
            print("\n⚠️  Interrupted by user")
            self.running = False
        
        # Wait for all threads to complete
        for thread in threads:
            thread.join(timeout=5)
        
        # Print results
        self.print_results()
    
    def print_results(self):
        """Print test results"""
        total_requests = self.results['successful'] + self.results['failed']
        avg_time = self.results['total_time'] / total_requests if total_requests > 0 else 0
        success_rate = (self.results['successful'] / total_requests * 100) if total_requests > 0 else 0
        
        print("\n" + "="*60)
        print("📊 LOAD TEST RESULTS")
        print("="*60)
        print(f"Total Requests:    {total_requests}")
        print(f"Successful:        {self.results['successful']} ({success_rate:.1f}%)")
        print(f"Failed:            {self.results['failed']}")
        print(f"Average Time:      {avg_time:.3f}s")
        print(f"Requests/sec:      {total_requests / self.duration:.2f}")
        print("="*60)
        
        if self.results['errors']:
            print(f"\n⚠️  Errors ({len(self.results['errors'])} total):")
            # Show first 10 errors
            for error in self.results['errors'][:10]:
                print(f"   - {error}")
            if len(self.results['errors']) > 10:
                print(f"   ... and {len(self.results['errors']) - 10} more")
        
        print("\n💡 Next steps:")
        print(f"   1. View metrics: {self.base_url}/metrics")
        print(f"   2. Check traces in AWS X-Ray Console")
        print(f"   3. Review logs: eb logs --stream")
        print(f"   4. Query CloudWatch Logs Insights")

class ScenarioTester:
    """Run specific test scenarios"""
    
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip('/')
        self.session = requests.Session()
    
    def scenario_happy_path(self):
        """Test normal user flow"""
        print("🎯 Running Happy Path Scenario...")
        
        # Create user
        username = f"test_user_{int(time.time())}"
        user_data = {
            "username": username,
            "email": f"{username}@example.com"
        }
        
        print("  1. Creating user...")
        response = self.session.post(f"{self.base_url}/api/users", json=user_data)
        if response.status_code != 201:
            print(f"  ❌ Failed to create user: {response.status_code}")
            return
        
        user_id = response.json().get('user_id')
        print(f"  ✅ User created: ID={user_id}")
        
        # Create orders
        print("  2. Creating orders...")
        for i in range(3):
            order_data = {
                "user_id": user_id,
                "product": f"Product {i+1}",
                "amount": (i+1) * 29.99
            }
            response = self.session.post(f"{self.base_url}/api/orders", json=order_data)
            if response.status_code != 201:
                print(f"  ❌ Failed to create order {i+1}")
            else:
                print(f"  ✅ Order {i+1} created")
        
        # Get user's orders
        print("  3. Retrieving orders...")
        response = self.session.get(f"{self.base_url}/api/orders")
        if response.status_code == 200:
            orders = response.json()
            print(f"  ✅ Retrieved {orders['count']} orders")
        
        print("✅ Happy Path Scenario Complete\n")
    
    def scenario_error_handling(self):
        """Test error scenarios"""
        print("🎯 Running Error Handling Scenario...")
        
        # Duplicate user
        print("  1. Testing duplicate user...")
        user_data = {"username": "duplicate_test", "email": "dup@test.com"}
        self.session.post(f"{self.base_url}/api/users", json=user_data)
        response = self.session.post(f"{self.base_url}/api/users", json=user_data)
        if response.status_code == 409:
            print("  ✅ Duplicate user correctly rejected")
        else:
            print(f"  ❌ Unexpected status: {response.status_code}")
        
        # Invalid data
        print("  2. Testing invalid data...")
        response = self.session.post(f"{self.base_url}/api/users", json={})
        if response.status_code == 400:
            print("  ✅ Invalid data correctly rejected")
        
        # Trigger error endpoint
        print("  3. Testing error endpoint...")
        response = self.session.get(f"{self.base_url}/api/error")
        if response.status_code == 500:
            print("  ✅ Error endpoint triggered correctly")
        
        print("✅ Error Handling Scenario Complete\n")
    
    def scenario_performance(self):
        """Test performance characteristics"""
        print("🎯 Running Performance Scenario...")
        
        # Test slow endpoint
        print("  1. Testing slow endpoint...")
        start = time.time()
        response = self.session.get(f"{self.base_url}/api/slow")
        elapsed = time.time() - start
        print(f"  ⏱️  Slow endpoint took {elapsed:.2f}s")
        
        # Concurrent requests
        print("  2. Testing concurrent requests...")
        threads = []
        for i in range(10):
            thread = threading.Thread(
                target=lambda: self.session.get(f"{self.base_url}/api/users")
            )
            thread.start()
            threads.append(thread)
        
        for thread in threads:
            thread.join()
        
        print("  ✅ Concurrent requests completed")
        print("✅ Performance Scenario Complete\n")

def main():
    parser = argparse.ArgumentParser(description='Load test Flask Observability App')
    parser.add_argument('url', help='Base URL of the application')
    parser.add_argument('--threads', type=int, default=10, help='Number of concurrent threads')
    parser.add_argument('--duration', type=int, default=60, help='Test duration in seconds')
    parser.add_argument('--scenario', choices=['load', 'happy', 'error', 'performance', 'all'],
                       default='load', help='Test scenario to run')
    
    args = parser.parse_args()
    
    if args.scenario == 'load':
        tester = LoadTester(args.url, args.threads, args.duration)
        tester.run()
    elif args.scenario == 'all' or args.scenario == 'happy':
        scenario = ScenarioTester(args.url)
        scenario.scenario_happy_path()
        if args.scenario == 'all':
            scenario.scenario_error_handling()
            scenario.scenario_performance()
    elif args.scenario == 'error':
        scenario = ScenarioTester(args.url)
        scenario.scenario_error_handling()
    elif args.scenario == 'performance':
        scenario = ScenarioTester(args.url)
        scenario.scenario_performance()

if __name__ == "__main__":
    main()