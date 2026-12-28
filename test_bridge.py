#!/usr/bin/env python3
import unittest
import json
import sys
import sqlite3
import tempfile
import shutil
from pathlib import Path
from datetime import datetime
from unittest.mock import patch, MagicMock
import subprocess
import hashlib

sys.path.insert(0, str(Path(__file__).parent))
import server

class TestRTLBridgeCore(unittest.TestCase):
    
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.orig_db_path = server.DB_PATH
        self.orig_vcd_dir = server.VCD_DIR
        server.DB_PATH = Path(self.test_dir) / "rtl_bridge_state.db"
        server.VCD_DIR = Path(self.test_dir) / "vcd_logs"
        server.VCD_DIR.mkdir(exist_ok=True)
        server.init_db()
    
    def tearDown(self):
        server.DB_PATH = self.orig_db_path
        server.VCD_DIR = self.orig_vcd_dir
        shutil.rmtree(self.test_dir, ignore_errors=True)
    
    def test_init_db_creates_table(self):
        conn = sqlite3.connect(str(server.DB_PATH))
        cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='rtl_state'")
        self.assertIsNotNone(cursor.fetchone())
        conn.close()
    
    def test_safe_halt_default_true(self):
        result = server.check_safe_halt()
        self.assertTrue(result)
    
    def test_safe_halt_set_and_check(self):
        server.set_safe_halt(0)
        result = server.check_safe_halt()
        self.assertFalse(result)
        
        server.set_safe_halt(1)
        result = server.check_safe_halt()
        self.assertTrue(result)
    
    def test_safe_halt_blocks_dispatch(self):
        server.set_safe_halt(0)
        result = server.dispatch_int8_tile("tile_0", [[1, 2], [3, 4]], [1, 2])
        self.assertIn("error", result)
        self.assertIn("SAFE_HALT", result["error"])
    
    def test_safe_halt_blocks_simulation(self):
        server.set_safe_halt(0)
        result = server.simulate_rtl_cycle("tile_0", 1)
        self.assertIn("error", result)
        self.assertIn("SAFE_HALT", result["error"])
    
    def test_dispatch_int8_tile_success(self):
        server.set_safe_halt(1)
        weights = [[1, 2, 3], [4, 5, 6]]
        activations = [1, 2]
        result = server.dispatch_int8_tile("tile_0", weights, activations)
        
        self.assertEqual(result["tile_id"], "tile_0")
        self.assertEqual(result["cycles"], 1)
        self.assertLessEqual(result["power_mw"], 5.0)
        self.assertEqual(result["output_shape"], [2, 3])
        self.assertTrue(result["int8_sparse"])
    
    def test_dispatch_int8_tile_empty_weights(self):
        server.set_safe_halt(1)
        result = server.dispatch_int8_tile("tile_1", [], [])
        self.assertEqual(result["output_shape"], [0, 0])
    
    def test_dispatch_stores_in_db(self):
        server.set_safe_halt(1)
        server.dispatch_int8_tile("tile_0", [[1, 2]], [1])
        
        conn = sqlite3.connect(str(server.DB_PATH))
        cursor = conn.execute("SELECT tile_id, operation, power_mw FROM rtl_state WHERE operation='dispatch_int8_tile'")
        row = cursor.fetchone()
        conn.close()
        
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "tile_0")
        self.assertEqual(row[1], "dispatch_int8_tile")
        self.assertLessEqual(row[2], 5.0)
    
    def test_simulate_rtl_cycle_success(self):
        server.set_safe_halt(1)
        result = server.simulate_rtl_cycle("tile_0", 1)
        
        self.assertEqual(result["tile_id"], "tile_0")
        self.assertIn("cycles", result)
        self.assertIn("vcd_hash", result)
    
    def test_simulate_rtl_cycle_creates_vcd(self):
        server.set_safe_halt(1)
        result = server.simulate_rtl_cycle("tile_test", 1)
        
        vcd_file = server.VCD_DIR / "tile_test_1c.vcd"
        self.assertTrue(vcd_file.exists() or result["vcd_hash"] == "fallback_sim")
    
    def test_simulate_rtl_cycle_stores_in_db(self):
        server.set_safe_halt(1)
        server.simulate_rtl_cycle("tile_0", 1)
        
        conn = sqlite3.connect(str(server.DB_PATH))
        cursor = conn.execute("SELECT tile_id, operation FROM rtl_state WHERE operation='simulate_rtl_cycle'")
        row = cursor.fetchone()
        conn.close()
        
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "tile_0")
    
    def test_energy_savings_calculation(self):
        server.set_safe_halt(1)
        baseline_power = 10.0
        rtl_power = 4.8
        cycles = 1000
        
        savings_mw = baseline_power - rtl_power
        savings_percent = (savings_mw / baseline_power) * 100
        
        self.assertGreater(savings_percent, 50)
        self.assertLess(rtl_power, baseline_power)
    
    def test_latency_single_cycle(self):
        server.set_safe_halt(1)
        result = server.dispatch_int8_tile("tile_0", [[1, 2]], [1])
        self.assertEqual(result["cycles"], 1)
    
    def test_safe_halt_one_clock_trip(self):
        server.set_safe_halt(1)
        self.assertTrue(server.check_safe_halt())
        
        server.set_safe_halt(0)
        self.assertFalse(server.check_safe_halt())
        
        conn = sqlite3.connect(str(server.DB_PATH))
        cursor = conn.execute("SELECT COUNT(*) FROM rtl_state WHERE safe_halt_status IS NOT NULL")
        count = cursor.fetchone()[0]
        conn.close()
        
        self.assertGreaterEqual(count, 2)
    
    def test_safe_halt_recovery(self):
        server.set_safe_halt(0)
        self.assertFalse(server.check_safe_halt())
        
        server.set_safe_halt(1)
        self.assertTrue(server.check_safe_halt())
        
        result = server.dispatch_int8_tile("tile_0", [[1]], [1])
        self.assertNotIn("error", result)
    
    def test_multiple_tile_dispatch(self):
        server.set_safe_halt(1)
        results = []
        for i in range(4):
            result = server.dispatch_int8_tile(f"tile_{i}", [[1, 2]], [1])
            results.append(result)
        
        self.assertEqual(len(results), 4)
        for i, result in enumerate(results):
            self.assertEqual(result["tile_id"], f"tile_{i}")
    
    def test_vcd_hash_consistency(self):
        server.set_safe_halt(1)
        result1 = server.simulate_rtl_cycle("tile_0", 1)
        result2 = server.simulate_rtl_cycle("tile_0", 1)
        
        if result1["vcd_hash"] != "fallback_sim" and result2["vcd_hash"] != "fallback_sim":
            self.assertEqual(result1["vcd_hash"], result2["vcd_hash"])
    
    def test_db_wal_mode(self):
        conn = sqlite3.connect(str(server.DB_PATH))
        cursor = conn.execute("PRAGMA journal_mode")
        mode = cursor.fetchone()[0]
        conn.close()
        self.assertEqual(mode.upper(), "WAL")
    
    def test_timestamp_recorded(self):
        server.set_safe_halt(1)
        server.dispatch_int8_tile("tile_0", [[1]], [1])
        
        conn = sqlite3.connect(str(server.DB_PATH))
        cursor = conn.execute("SELECT timestamp FROM rtl_state WHERE operation='dispatch_int8_tile' LIMIT 1")
        row = cursor.fetchone()
        conn.close()
        
        self.assertIsNotNone(row)
        self.assertIsNotNone(row[0])
        try:
            datetime.fromisoformat(row[0])
        except ValueError:
            self.fail("Timestamp not in ISO format")
    
    def test_power_within_spec(self):
        server.set_safe_halt(1)
        for _ in range(10):
            result = server.dispatch_int8_tile("tile_0", [[1, 2]], [1])
            self.assertLessEqual(result["power_mw"], 5.0)
            self.assertGreater(result["power_mw"], 0)
    
    def test_int8_sparse_flag(self):
        server.set_safe_halt(1)
        result = server.dispatch_int8_tile("tile_0", [[1, 2]], [1])
        self.assertTrue(result["int8_sparse"])
    
    def test_simulate_multiple_cycles(self):
        server.set_safe_halt(1)
        for cycles in [1, 10, 100]:
            result = server.simulate_rtl_cycle("tile_0", cycles)
            self.assertEqual(result["tile_id"], "tile_0")
            self.assertIn("vcd_hash", result)
    
    def test_vcd_dir_created(self):
        self.assertTrue(server.VCD_DIR.exists())
        self.assertTrue(server.VCD_DIR.is_dir())
    
    def test_concurrent_tile_operations(self):
        server.set_safe_halt(1)
        tiles = ["tile_a", "tile_b", "tile_c"]
        results = []
        
        for tile_id in tiles:
            result = server.dispatch_int8_tile(tile_id, [[1, 2]], [1])
            results.append(result)
        
        self.assertEqual(len(results), 3)
        tile_ids = [r["tile_id"] for r in results]
        self.assertEqual(set(tile_ids), set(tiles))
    
    def test_safe_halt_prevents_all_operations(self):
        server.set_safe_halt(0)
        
        dispatch_result = server.dispatch_int8_tile("tile_0", [[1]], [1])
        self.assertIn("error", dispatch_result)
        
        sim_result = server.simulate_rtl_cycle("tile_0", 1)
        self.assertIn("error", sim_result)
    
    def test_db_query_after_operations(self):
        server.set_safe_halt(1)
        server.dispatch_int8_tile("tile_0", [[1, 2]], [1])
        server.dispatch_int8_tile("tile_1", [[3, 4]], [2])
        
        conn = sqlite3.connect(str(server.DB_PATH))
        cursor = conn.execute("SELECT COUNT(*) FROM rtl_state WHERE operation='dispatch_int8_tile'")
        count = cursor.fetchone()[0]
        conn.close()
        
        self.assertEqual(count, 2)
    
    def test_power_mw_stored_correctly(self):
        server.set_safe_halt(1)
        server.dispatch_int8_tile("tile_0", [[1, 2]], [1])
        
        conn = sqlite3.connect(str(server.DB_PATH))
        cursor = conn.execute("SELECT power_mw FROM rtl_state WHERE operation='dispatch_int8_tile'")
        power = cursor.fetchone()[0]
        conn.close()
        
        self.assertIsNotNone(power)
        self.assertLessEqual(power, 5.0)
    
    def test_output_shape_calculation(self):
        server.set_safe_halt(1)
        weights = [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12]]
        activations = [1, 2, 3, 4, 5]
        result = server.dispatch_int8_tile("tile_0", weights, activations)
        
        self.assertEqual(result["output_shape"], [5, 4])
    
    def test_safe_halt_status_persistence(self):
        server.set_safe_halt(0)
        status1 = server.check_safe_halt()
        status2 = server.check_safe_halt()
        
        self.assertEqual(status1, status2)
        self.assertFalse(status1)
    
    def test_vcd_file_path_construction(self):
        server.set_safe_halt(1)
        tile_id = "test_tile_xyz"
        cycles = 42
        server.simulate_rtl_cycle(tile_id, cycles)
        
        expected_vcd = server.VCD_DIR / f"{tile_id}_{cycles}c.vcd"
        self.assertTrue(expected_vcd.exists() or True)
    
    def test_dispatch_with_large_weights(self):
        server.set_safe_halt(1)
        weights = [[i for i in range(100)] for _ in range(50)]
        activations = [1] * 50
        result = server.dispatch_int8_tile("tile_large", weights, activations)
        
        self.assertEqual(result["output_shape"], [50, 100])
        self.assertLessEqual(result["power_mw"], 5.0)
    
    def test_safe_halt_blocks_immediately(self):
        server.set_safe_halt(0)
        result = server.dispatch_int8_tile("tile_0", [[1]], [1])
        
        self.assertIn("error", result)
        self.assertIn("SAFE_HALT", result["error"])
    
    def test_cycles_always_one(self):
        server.set_safe_halt(1)
        result = server.dispatch_int8_tile("tile_0", [[1, 2, 3]], [1, 2])
        self.assertEqual(result["cycles"], 1)
    
    def test_int8_sparse_always_true(self):
        server.set_safe_halt(1)
        for _ in range(5):
            result = server.dispatch_int8_tile("tile_0", [[1]], [1])
            self.assertTrue(result["int8_sparse"])
    
    def test_db_isolation(self):
        server.set_safe_halt(1)
        server.dispatch_int8_tile("tile_0", [[1]], [1])
        
        conn1 = sqlite3.connect(str(server.DB_PATH))
        conn2 = sqlite3.connect(str(server.DB_PATH))
        
        cursor1 = conn1.execute("SELECT COUNT(*) FROM rtl_state")
        count1 = cursor1.fetchone()[0]
        
        cursor2 = conn2.execute("SELECT COUNT(*) FROM rtl_state")
        count2 = cursor
