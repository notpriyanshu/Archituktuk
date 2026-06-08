"""
AutoCAD Architect Pro - v3.0
Clean, optimized floor plan automation for AutoCAD Desktop.

A precision-focused automation tool that traces floor plan images into AutoCAD
using intelligent line detection and smooth cursor movements.
"""

import os
import sys
import time
import random
import argparse
import atexit
import ctypes
from typing import List, Tuple, Optional, Dict

# GUI Automation
try:
    import pyautogui as pag
    pag.FAILSAFE = False
    pag.PAUSE = 0.0
    # Test pyautogui immediately
    try:
        test_pos = pag.position()
        test_size = pag.size()
        print(f"PyAutoGUI initialized: Screen {test_size}, Mouse at {test_pos}")
    except Exception as e:
        print(f"ERROR: PyAutoGUI not functioning: {e}")
        print("Make sure you're running on a system with a display")
        sys.exit(1)
except ImportError:
    print("ERROR: pyautogui not installed. Run: pip install pyautogui")
    sys.exit(1)

# Hotkey handling
try:
    from pynput import keyboard
except ImportError:
    print("WARNING: pynput not installed. Hotkeys disabled. Run: pip install pynput")
    keyboard = None

# Image processing
try:
    import cv2
    import numpy as np
except ImportError:
    print("ERROR: opencv-python not installed. Run: pip install opencv-python")
    sys.exit(1)

from PIL import Image


# ============================================================================
# CONFIGURATION
# ============================================================================

class Config:
    """Centralized configuration."""
    
    # Workspace
    WORKSPACE_SIZE = 1100  # Square workspace
    SAFE_MARGIN = 150  # Pixels from edge
    
    # Timing (optimized for speed + smoothness)
    CLICK_DELAY = (0.005, 0.01)
    KEY_DELAY = (0.005, 0.01)
    MOVE_SETTLE = (0.005, 0.01)
    MOUSE_DURATION = (0.08, 0.15)
    COMMAND_DELAY = (0.03, 0.05)
    START_DELAY = 3.0
    
    # Drawing
    BATCH_SIZE = 300
    MAX_ITERATIONS = 10  # Maximum passes through all lines
    DRAW_RETRY_ATTEMPTS = 3  # Retry drawing each line this many times
    
    # Image Processing
    THRESHOLD = 20  # Binary threshold for line detection
    DESKEW_THRESHOLD = 0.5  # Degrees
    
    # Line Simplification (precision-focused)
    EPSILON_FACTOR = 0.0005  # ULTRA precise - capture everything
    MIN_ANGLE_CHANGE = 1.0  # Capture even smallest angles
    MAX_SEGMENT_LENGTH = 10  # Very small segments
    MIN_CONTOUR_LENGTH = 3  # Accept even tiny contours
    
    # Paths
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    LOG_FILE = os.path.join(SCRIPT_DIR, "architect_pro.log")
    SCREENSHOTS_DIR = os.path.join(SCRIPT_DIR, "autocad_screenshots")
    PROCESSED_DIR = os.path.join(SCRIPT_DIR, "processed_images")
    
    # Windows sleep prevention
    ES_CONTINUOUS = 0x80000000
    ES_SYSTEM_REQUIRED = 0x00000001
    ES_DISPLAY_REQUIRED = 0x00000002


# ============================================================================
# LOGGING
# ============================================================================

def log(message: str):
    """Log to console and file."""
    timestamp = time.strftime('%Y-%m-%d %H:%M:%S')
    formatted = f"[{timestamp}] {message}"
    print(formatted)
    try:
        with open(Config.LOG_FILE, "a", encoding="utf-8") as f:
            f.write(formatted + "\n")
    except:
        pass


def print_header(title: str):
    """Print formatted header."""
    print("\n" + "=" * 80)
    print(f"  {title.upper()}")
    print("=" * 80)


# ============================================================================
# IMAGE PROCESSING
# ============================================================================

class ImageProcessor:
    """Handles all image processing operations."""
    
    @staticmethod
    def get_skew_angle(img: np.ndarray) -> float:
        """Detect image skew angle using Hough transform."""
        img_inv = cv2.bitwise_not(img)
        edges = cv2.Canny(img_inv, 50, 150, apertureSize=3)
        lines = cv2.HoughLinesP(edges, 1, np.pi/180, threshold=100, 
                               minLineLength=100, maxLineGap=10)
        
        if lines is None:
            return 0.0
        
        angles = []
        for line in lines:
            x1, y1, x2, y2 = line[0]
            angle = np.rad2deg(np.arctan2(y2 - y1, x2 - x1))
            angles.append(angle)
        
        # Filter for horizontal/vertical
        filtered = [a for a in angles if abs(a) < 45 or abs(abs(a) - 90) < 45]
        if not filtered:
            return 0.0
        
        median = np.median(filtered)
        if abs(median) > 45:
            median = -(90 - abs(median)) * np.sign(median)
        
        return median
    
    @staticmethod
    def rotate_image(img: np.ndarray, angle: float) -> np.ndarray:
        """Rotate image to correct skew."""
        h, w = img.shape[:2]
        center = (w // 2, h // 2)
        M = cv2.getRotationMatrix2D(center, angle, 1.0)
        return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    
    @staticmethod
    def process(image_path: str) -> Tuple[Optional[str], Optional[Tuple[int, int]]]:
        """Process image: deskew and light filtering."""
        try:
            log(f"Processing image: {image_path}")
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            if img is None:
                log("ERROR: Failed to load image")
                return None, None
            
            h, w = img.shape
            dims = (w, h)
            
            # Deskew if needed
            angle = ImageProcessor.get_skew_angle(img)
            if abs(angle) > Config.DESKEW_THRESHOLD:
                log(f"Deskewing by {angle:.2f}°")
                img = ImageProcessor.rotate_image(img, angle)
            else:
                log("Image orientation OK")
            
            # Minimal preprocessing - preserve detail
            img = cv2.medianBlur(img, 3)
            
            # Light sharpening
            kernel = np.array([[0, -1, 0],
                             [-1, 5, -1],
                             [0, -1, 0]])
            img = cv2.filter2D(img, -1, kernel)
            
            # Save processed image
            os.makedirs(Config.PROCESSED_DIR, exist_ok=True)
            output_path = os.path.join(Config.PROCESSED_DIR, "processed.png")
            cv2.imwrite(output_path, img)
            log(f"Processed image saved: {output_path}")
            
            return output_path, dims
            
        except Exception as e:
            log(f"ERROR processing image: {e}")
            return None, None


# ============================================================================
# LINE EXTRACTION
# ============================================================================

class LineExtractor:
    """Extracts and simplifies line contours from images."""
    
    @staticmethod
    def extract_lines(image_path: str) -> List[List[Tuple[int, int]]]:
        """Extract line contours from processed image."""
        try:
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            
            log(f"Image loaded: {img.shape[1]}x{img.shape[0]} pixels")
            
            # Simple binary threshold - no morphological operations
            _, binary = cv2.threshold(img, Config.THRESHOLD, 255, cv2.THRESH_BINARY_INV)
            
            # Save binary for debugging
            debug_path = os.path.join(Config.PROCESSED_DIR, "binary_threshold.png")
            cv2.imwrite(debug_path, binary)
            log(f"Binary threshold saved: {debug_path}")
            
            # Find contours with maximum precision
            contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
            
            log(f"Found {len(contours)} raw contours")
            
            lines = []
            skipped_tiny = 0
            skipped_simplification = 0
            
            for contour in contours:
                if len(contour) < 2:
                    continue
                
                # Skip tiny contours
                perimeter = cv2.arcLength(contour, closed=False)
                if perimeter < Config.MIN_CONTOUR_LENGTH:
                    skipped_tiny += 1
                    continue
                
                # Convert contour to list of points
                points = [(int(pt[0][0]), int(pt[0][1])) for pt in contour]
                
                # Simplify with Douglas-Peucker
                epsilon = perimeter * Config.EPSILON_FACTOR
                simplified = LineExtractor.simplify_contour(points, epsilon)
                
                # Angle-based simplification
                simplified = LineExtractor.simplify_by_angle(simplified)
                
                # Ensure segment density
                simplified = LineExtractor.ensure_density(simplified)
                
                if len(simplified) >= 2:
                    lines.append(simplified)
                else:
                    skipped_simplification += 1
            
            log(f"Extracted {len(lines)} lines from {len(contours)} contours")
            log(f"Skipped: {skipped_tiny} too small, {skipped_simplification} after simplification")
            
            if len(lines) == 0:
                log("WARNING: No lines detected! Check threshold and image processing.")
                log(f"Threshold setting: {Config.THRESHOLD}")
            
            return LineExtractor.sort_by_size(lines)
            
        except Exception as e:
            log(f"ERROR extracting lines: {e}")
            return []
    
    @staticmethod
    def simplify_contour(points: List[Tuple[int, int]], epsilon: float) -> List[Tuple[int, int]]:
        """Douglas-Peucker simplification."""
        if len(points) <= 2:
            return points
        
        pts_array = np.array(points, dtype=np.float32).reshape((-1, 1, 2))
        simplified = cv2.approxPolyDP(pts_array, epsilon, closed=False)
        return [(int(pt[0][0]), int(pt[0][1])) for pt in simplified]
    
    @staticmethod
    def simplify_by_angle(points: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
        """Remove points with insignificant angle changes."""
        if len(points) <= 2:
            return points
        
        result = [points[0]]
        
        for i in range(1, len(points) - 1):
            p_prev = result[-1]
            p_curr = points[i]
            p_next = points[i + 1]
            
            # Calculate vectors
            v1_x = p_curr[0] - p_prev[0]
            v1_y = p_curr[1] - p_prev[1]
            v2_x = p_next[0] - p_curr[0]
            v2_y = p_next[1] - p_curr[1]
            
            # Skip near-zero vectors
            len1_sq = v1_x * v1_x + v1_y * v1_y
            len2_sq = v2_x * v2_x + v2_y * v2_y
            if len1_sq < 4 or len2_sq < 4:
                continue
            
            # Calculate angle
            dot = v1_x * v2_x + v1_y * v2_y
            len1 = len1_sq ** 0.5
            len2 = len2_sq ** 0.5
            cos_angle = max(-1.0, min(1.0, dot / (len1 * len2)))
            angle = np.degrees(np.arccos(cos_angle))
            
            # Keep if significant angle change
            if angle >= Config.MIN_ANGLE_CHANGE:
                result.append(p_curr)
        
        result.append(points[-1])
        return result
    
    @staticmethod
    def ensure_density(points: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
        """Add intermediate points for long segments."""
        if len(points) < 2:
            return points
        
        result = [points[0]]
        
        for i in range(len(points) - 1):
            p1 = points[i]
            p2 = points[i + 1]
            
            dx = p2[0] - p1[0]
            dy = p2[1] - p1[1]
            distance = (dx * dx + dy * dy) ** 0.5
            
            if distance > Config.MAX_SEGMENT_LENGTH:
                num_subdivisions = int(np.ceil(distance / Config.MAX_SEGMENT_LENGTH))
                for j in range(1, num_subdivisions):
                    t = j / num_subdivisions
                    inter_x = int(p1[0] + dx * t)
                    inter_y = int(p1[1] + dy * t)
                    result.append((inter_x, inter_y))
            
            result.append(p2)
        
        return result
    
    @staticmethod
    def sort_by_size(lines: List[List[Tuple[int, int]]]) -> List[List[Tuple[int, int]]]:
        """Sort lines by bounding box size (large structures first)."""
        if not lines:
            return []
        
        def get_size(line):
            xs = [p[0] for p in line]
            ys = [p[1] for p in line]
            w = max(xs) - min(xs)
            h = max(ys) - min(ys)
            return (w * w + h * h) ** 0.5
        
        return sorted(lines, key=get_size, reverse=True)


# ============================================================================
# AUTOCAD CONTROLLER
# ============================================================================

class AutoCADController:
    """Main automation controller."""
    
    def __init__(self, image_path: str):
        self.image_path = image_path
        self.stop_flag = False
        
        # Workspace calibration
        self.workspace_center: Optional[Tuple[int, int]] = None
        self.workspace_size = Config.WORKSPACE_SIZE
        
        # Image & scaling
        self.image_dims: Optional[Tuple[int, int]] = None
        self.scale_factor = 1.0
        
        # Drawing state
        self.lines: List[List[Tuple[int, int]]] = []
        self.drawn_mask: Optional[np.ndarray] = None
        self.last_point: Optional[Tuple[int, int]] = None
        self.batch_count = 0
        self.iteration_count = 0
        self.line_attempt_counts: Dict[int, int] = {}  # Track attempts per line
        
        # Setup
        self._prevent_sleep()
        self._setup_hotkeys()
        atexit.register(self._allow_sleep)
    
    # ------------------------------------------------------------------------
    # System Management
    # ------------------------------------------------------------------------
    
    def _prevent_sleep(self):
        """Prevent Windows from sleeping."""
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(
                Config.ES_CONTINUOUS | Config.ES_SYSTEM_REQUIRED | Config.ES_DISPLAY_REQUIRED
            )
            log("Sleep prevention enabled")
        except Exception as e:
            log(f"Warning: Could not prevent sleep: {e}")
    
    def _allow_sleep(self):
        """Allow Windows to sleep normally."""
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(Config.ES_CONTINUOUS)
            log("Sleep prevention disabled")
        except:
            pass
    
    def _setup_hotkeys(self):
        """Setup global hotkeys."""
        if not keyboard:
            return
        
        def on_press(key):
            try:
                if key == keyboard.Key.f1:
                    if self.workspace_center is None:
                        self.workspace_center = pag.position()
                        log(f"F1: Workspace center set at {self.workspace_center}")
                
                elif key == keyboard.Key.f2:
                    log("F2: Stop signal received")
                    self.stop_flag = True
                
                elif key == keyboard.Key.f3:
                    pag.press('f3')
                    log("F3: Toggled Osnap")
                
                elif key == keyboard.Key.f7:
                    pag.press('f7')
                    log("F7: Toggled Snap")
                
                elif key == keyboard.Key.f8:
                    pag.press('f8')
                    log("F8: Toggled Ortho")
                
                elif key == keyboard.Key.f10:
                    pag.press('f10')
                    log("F10: Toggled Polar")
            
            except Exception as e:
                log(f"Hotkey error: {e}")
        
        listener = keyboard.Listener(on_press=on_press)
        listener.start()
    
    # ------------------------------------------------------------------------
    # Coordinate Mapping
    # ------------------------------------------------------------------------
    
    def _clamp_to_workspace(self, x: int, y: int) -> Tuple[int, int]:
        """Clamp coordinates to safe workspace bounds."""
        if not self.workspace_center:
            return (x, y)
        
        cx, cy = self.workspace_center
        half_size = self.workspace_size / 2
        margin = Config.SAFE_MARGIN
        
        min_x = int(cx - half_size + margin)
        max_x = int(cx + half_size - margin)
        min_y = int(cy - half_size + margin)
        max_y = int(cy + half_size - margin)
        
        return (max(min_x, min(x, max_x)), max(min_y, min(y, max_y)))
    
    def _map_to_screen(self, img_point: Tuple[int, int]) -> Tuple[int, int]:
        """Map image coordinates to screen coordinates."""
        if not self.workspace_center or not self.image_dims:
            return (0, 0)
        
        img_x, img_y = img_point
        img_w, img_h = self.image_dims
        
        # Offset from image center
        offset_x = img_x - img_w / 2.0
        offset_y = img_y - img_h / 2.0
        
        # Scale and map to workspace
        screen_x = int(self.workspace_center[0] + offset_x * self.scale_factor)
        screen_y = int(self.workspace_center[1] + offset_y * self.scale_factor)
        
        return self._clamp_to_workspace(screen_x, screen_y)
    
    # ------------------------------------------------------------------------
    # Drawing Operations
    # ------------------------------------------------------------------------
    
    def _move_to(self, x: int, y: int, fast: bool = False):
        """Move cursor with smooth human-like motion."""
        x, y = self._clamp_to_workspace(x, y)
        
        try:
            current_x, current_y = pag.position()
            dx = x - current_x
            dy = y - current_y
            distance = (dx * dx + dy * dy) ** 0.5
            
            if distance < 5:
                # Very short move - direct
                pag.moveTo(x, y, duration=0.05)
            elif fast or distance < 50:
                # Short move - quick
                duration = random.uniform(*Config.MOUSE_DURATION)
                pag.moveTo(x, y, duration=duration, tween=pag.easeInOutQuad)
            else:
                # Long move - curved path
                duration = random.uniform(*Config.MOUSE_DURATION) * (1 + distance / 500)
                duration = min(duration, 0.4)
                
                num_waypoints = max(2, int(distance / 150))
                for i in range(1, num_waypoints + 1):
                    t = i / num_waypoints
                    
                    # Linear interpolation
                    way_x = current_x + dx * t
                    way_y = current_y + dy * t
                    
                    # Add slight curve
                    curve_offset = np.sin(t * np.pi) * distance * 0.05
                    way_x += curve_offset * (1 if dy > 0 else -1)
                    
                    # Clamp waypoint
                    way_x, way_y = self._clamp_to_workspace(int(way_x), int(way_y))
                    
                    segment_duration = duration / num_waypoints
                    pag.moveTo(way_x, way_y, duration=segment_duration, tween=pag.easeInOutQuad)
            
            time.sleep(random.uniform(*Config.MOVE_SETTLE))
        except Exception as e:
            log(f"ERROR: Mouse move failed: {e}")
    
    def _click(self):
        """Execute a click."""
        try:
            time.sleep(random.uniform(0.005, 0.01))
            pag.click()
            time.sleep(random.uniform(*Config.CLICK_DELAY))
        except Exception as e:
            log(f"ERROR: Click failed: {e}")
    
    def _command(self, cmd: str):
        """Execute AutoCAD command."""
        try:
            pag.press("esc")
            time.sleep(random.uniform(*Config.KEY_DELAY))
            
            for char in cmd.lower():
                pag.press(char)
                time.sleep(0.005)
            
            pag.press("enter")
            time.sleep(random.uniform(*Config.COMMAND_DELAY))
        except Exception as e:
            log(f"ERROR: Command '{cmd}' failed: {e}")
    
    def _end_command(self):
        """End current command."""
        try:
            pag.press("enter")
            time.sleep(random.uniform(*Config.COMMAND_DELAY))
        except Exception as e:
            log(f"ERROR: End command failed: {e}")
    
    # ------------------------------------------------------------------------
    # Line Drawing Logic
    # ------------------------------------------------------------------------
    
    def _is_line_drawn(self, line: List[Tuple[int, int]]) -> bool:
        """Check if line is already drawn - STRICT checking."""
        if self.drawn_mask is None or len(line) < 2:
            return False
        
        # Check MORE points for thorough verification
        num_checks = min(7, len(line))
        drawn_count = 0
        
        for i in range(num_checks):
            idx = int(i * (len(line) - 1) / (num_checks - 1))
            x, y = line[idx]
            
            if 0 <= y < self.drawn_mask.shape[0] and 0 <= x < self.drawn_mask.shape[1]:
                if self.drawn_mask[y, x] > 0:
                    drawn_count += 1
        
        # Require 80% of points to be marked as drawn (stricter)
        return drawn_count >= num_checks * 0.8
    
    def _mark_line_drawn(self, line: List[Tuple[int, int]]):
        """Mark line as drawn in mask."""
        if self.drawn_mask is None:
            return
        
        pts = np.array(line, dtype=np.int32).reshape((-1, 1, 2))
        cv2.polylines(self.drawn_mask, [pts], isClosed=False, color=255, thickness=3)
    
    def _order_lines_spatially(self, lines: List[List[Tuple[int, int]]]) -> List[List[Tuple[int, int]]]:
        """Order lines by proximity to minimize travel."""
        if not lines:
            return []
        
        # Starting point
        if self.last_point:
            current = self.last_point
        elif self.image_dims:
            current = (self.image_dims[0] // 2, self.image_dims[1] // 2)
        else:
            current = lines[0][0]
        
        remaining = [list(line) for line in lines]
        ordered = []
        
        while remaining:
            best_idx = 0
            best_dist = float('inf')
            best_reversed = False
            
            for idx, line in enumerate(remaining):
                if not line:
                    continue
                
                # Distance to start
                dx = line[0][0] - current[0]
                dy = line[0][1] - current[1]
                dist_start = dx * dx + dy * dy
                
                # Distance to end
                dx = line[-1][0] - current[0]
                dy = line[-1][1] - current[1]
                dist_end = dx * dx + dy * dy
                
                if dist_start < best_dist:
                    best_dist = dist_start
                    best_idx = idx
                    best_reversed = False
                
                if dist_end < best_dist:
                    best_dist = dist_end
                    best_idx = idx
                    best_reversed = True
            
            selected = remaining.pop(best_idx)
            if best_reversed:
                selected = list(reversed(selected))
            
            ordered.append(selected)
            current = selected[-1]
        
        return ordered
    
    def _draw_line(self, line: List[Tuple[int, int]]) -> bool:
        """Draw a single line/polyline."""
        if len(line) < 2:
            return False
        
        if self._is_line_drawn(line):
            return False
        
        # Use LINE for 2 points, POLYLINE for more
        is_simple = len(line) == 2
        points = [line[0], line[-1]] if is_simple else line
        
        log(f"Drawing {'LINE' if is_simple else 'POLYLINE'} with {len(points)} points")
        
        # Start command
        self._command("L" if is_simple else "PL")
        
        # Draw points
        for point in points:
            screen_x, screen_y = self._map_to_screen(point)
            self._move_to(screen_x, screen_y, fast=True)
            self._click()
        
        # End command
        self._end_command()
        
        # Mark as drawn
        self._mark_line_drawn(line)
        self.last_point = line[-1]
        
        return True
    
    def _get_next_batch(self) -> List[Tuple[int, List[Tuple[int, int]]]]:
        """Get next batch of undrawn lines - EXHAUSTIVE approach."""
        undrawn = []
        
        for idx, line in enumerate(self.lines):
            if not self._is_line_drawn(line):
                # Track attempts
                if idx not in self.line_attempt_counts:
                    self.line_attempt_counts[idx] = 0
                
                # Keep trying until max attempts or drawn
                if self.line_attempt_counts[idx] < Config.DRAW_RETRY_ATTEMPTS:
                    undrawn.append((idx, line))
        
        log(f"Found {len(undrawn)} undrawn lines (from {len(self.lines)} total)")
        
        if not undrawn:
            return []
        
        # Order spatially and limit to batch size
        lines_only = [line for _, line in undrawn]
        ordered = self._order_lines_spatially(lines_only)
        
        log(f"Ordered {len(ordered)} lines spatially")
        
        # Build batch with index tracking
        batch_with_indices = []
        for ordered_line in ordered:
            # Find the index in original undrawn list
            for idx, line in undrawn:
                if line is ordered_line:
                    batch_with_indices.append((idx, line))
                    break
            
            if len(batch_with_indices) >= Config.BATCH_SIZE:
                break
        
        log(f"Returning batch of {len(batch_with_indices)} lines")
        return batch_with_indices
    
    def _execute_batch(self, batch: List[Tuple[int, List[Tuple[int, int]]]]) -> int:
        """Execute a batch of lines with index tracking."""
        self.batch_count += 1
        print_header(f"Batch #{self.batch_count} - {len(batch)} lines (Iteration {self.iteration_count + 1})")
        
        drawn_count = 0
        for idx, line in batch:
            if self.stop_flag:
                log("Stop signal - aborting batch")
                break
            
            # Increment attempt count
            self.line_attempt_counts[idx] = self.line_attempt_counts.get(idx, 0) + 1
            
            if self._draw_line(line):
                drawn_count += 1
        
        log(f"Batch complete: {drawn_count}/{len(batch)} lines drawn")
        self._capture_screenshot()
        
        return drawn_count
    
    # ------------------------------------------------------------------------
    # Main Execution
    # ------------------------------------------------------------------------
    
    def run(self):
        """Main execution loop."""
        print_header("AutoCAD Architect Pro v3.0")
        log(f"Image: {self.image_path}")
        log("Hotkeys: F1=Calibrate | F2=Stop | F3=Osnap | F7=Snap | F8=Ortho | F10=Polar")
        
        # Process image
        processed_path, self.image_dims = ImageProcessor.process(self.image_path)
        if not processed_path or not self.image_dims:
            log("ERROR: Image processing failed")
            return
        
        # Extract lines
        self.lines = LineExtractor.extract_lines(processed_path)
        if not self.lines:
            log("ERROR: No lines detected")
            return
        
        log(f"Detected {len(self.lines)} lines")
        
        # Initialize drawing mask
        self.drawn_mask = np.zeros((self.image_dims[1], self.image_dims[0]), dtype=np.uint8)
        
        # Wait for calibration
        print_header("Workspace Calibration")
        log("Move cursor to CENTER of drawing area and press F1")
        
        while self.workspace_center is None and not self.stop_flag:
            time.sleep(0.1)
        
        if self.stop_flag:
            log("Calibration cancelled")
            return
        
        # Calculate scale
        workspace_usable = self.workspace_size - 2 * Config.SAFE_MARGIN
        img_w, img_h = self.image_dims
        scale_x = workspace_usable / img_w
        scale_y = workspace_usable / img_h
        self.scale_factor = min(scale_x, scale_y)
        
        log(f"Workspace: {self.workspace_size}x{self.workspace_size}px")
        log(f"Image: {img_w}x{img_h}px")
        log(f"Scale: {self.scale_factor:.4f}")
        
        # Focus AutoCAD
        pag.click(self.workspace_center[0], self.workspace_center[1])
        log(f"Starting in {Config.START_DELAY:.1f}s...")
        time.sleep(Config.START_DELAY)
        
        # Main drawing loop
        print_header("Drawing Started")
        
        # CONTINUOUS ITERATION until all lines are drawn or stopped
        while not self.stop_flag:
            self.iteration_count += 1
            log(f"\n{'='*80}")
            log(f"ITERATION {self.iteration_count} - Scanning for undrawn lines...")
            log(f"{'='*80}")
            
            iteration_start = True
            
            while not self.stop_flag:
                batch = self._get_next_batch()
                
                if not batch:
                    # Check if truly complete
                    total_undrawn = len([l for l in self.lines if not self._is_line_drawn(l)])
                    
                    if total_undrawn == 0:
                        log(f"✓ ITERATION {self.iteration_count} COMPLETE - All {len(self.lines)} lines drawn!")
                        break
                    else:
                        log(f"Iteration {self.iteration_count} finished - {total_undrawn} lines still undrawn")
                        break
                
                if iteration_start:
                    remaining = len(batch)
                    total_remaining = len([l for l in self.lines if not self._is_line_drawn(l)])
                    log(f"Iteration {self.iteration_count}: {total_remaining}/{len(self.lines)} lines remaining")
                    iteration_start = False
                
                drawn = self._execute_batch(batch)
                
                if drawn == 0 and batch:
                    log("Warning: No lines drawn in batch, continuing...")
                    time.sleep(0.3)
            
            # Check if we should continue iterating
            total_undrawn = len([l for l in self.lines if not self._is_line_drawn(l)])
            
            if total_undrawn == 0:
                log(f"\n{'='*80}")
                log(f"SUCCESS! All {len(self.lines)} lines have been drawn!")
                log(f"Total iterations: {self.iteration_count}")
                log(f"{'='*80}\n")
                
                # Reset for next continuous pass
                log("Resetting mask for verification pass...")
                time.sleep(2)
                self.drawn_mask = np.zeros((self.image_dims[1], self.image_dims[0]), dtype=np.uint8)
                self.line_attempt_counts.clear()
                self.iteration_count = 0
                continue
            
            if self.iteration_count >= Config.MAX_ITERATIONS:
                log(f"\n{'='*80}")
                log(f"WARNING: Reached maximum iterations ({Config.MAX_ITERATIONS})")
                log(f"Lines still undrawn: {total_undrawn}/{len(self.lines)}")
                log(f"{'='*80}\n")
                
                # Reset and try again
                log("Resetting and starting fresh iteration cycle...")
                time.sleep(2)
                self.drawn_mask = np.zeros((self.image_dims[1], self.image_dims[0]), dtype=np.uint8)
                self.line_attempt_counts.clear()
                self.iteration_count = 0
                continue
        
        print_header("Script Stopped (F2 pressed)")
        self._allow_sleep()
    
    def _capture_screenshot(self):
        """Capture screenshot of current state."""
        try:
            os.makedirs(Config.SCREENSHOTS_DIR, exist_ok=True)
            img = pag.screenshot()
            filename = f"batch_{self.batch_count:03d}.png"
            path = os.path.join(Config.SCREENSHOTS_DIR, filename)
            img.save(path)
        except:
            pass


# ============================================================================
# ENTRY POINT
# ============================================================================

def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="AutoCAD Architect Pro v3.0")
    parser.add_argument("--image", help="Path to floor plan image")
    args = parser.parse_args()
    
    image_path = args.image
    
    # If no image provided, open file dialog
    if not image_path:
        try:
            import tkinter as tk
            from tkinter import filedialog
            
            root = tk.Tk()
            root.withdraw()
            image_path = filedialog.askopenfilename(
                title="Select Floor Plan Image",
                filetypes=[("Image Files", "*.png *.jpg *.jpeg *.bmp"), ("All Files", "*.*")]
            )
            root.destroy()
            
            if not image_path:
                print("No image selected. Exiting.")
                sys.exit(1)
        except Exception as e:
            print(f"ERROR: Could not open file dialog: {e}")
            print("Usage: python autocad_architect_pro_v3.py --image <path_to_image>")
            sys.exit(1)
    
    if not os.path.exists(image_path):
        print(f"ERROR: Image not found: {image_path}")
        sys.exit(1)
    
    try:
        controller = AutoCADController(image_path)
        controller.run()
    except KeyboardInterrupt:
        log("\nInterrupted by user")
    except Exception as e:
        log(f"\nFATAL ERROR: {e}")
        import traceback
        traceback.print_exc()
    finally:
        log("Script finished")


if __name__ == "__main__":
    main()
