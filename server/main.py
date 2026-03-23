#!/usr/bin/env python
# -*- coding: utf-8 -*-

import grpc
from concurrent import futures
import time
import sys
import os
import json
import logging
import random

# Ensure we can import the generated protobuf modules
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# These will be generated
import captcha_pb2
import captcha_pb2_grpc

from camoufox.sync_api import Camoufox
from browserforge.fingerprints import Screen
from learning import learning_manager

# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

constrains = Screen(max_width=600, max_height=1200)


def drag_slider(page):
    try:
        slider = page.wait_for_selector("#aliyunCaptcha-sliding-slider", timeout=5000)
        if not slider:
            return None, None

        box = slider.bounding_box()
        if not box:
            return None, None

        # Simulate human behavior: Start from a random position within the viewport
        viewport = page.viewport_size
        if viewport:
            width = viewport["width"]
            height = viewport["height"]
            # Pick a random point inside the viewport
            rand_x = random.randint(int(width * 0.1), int(width * 0.9))
            rand_y = random.randint(int(height * 0.1), int(height * 0.9))

            page.mouse.move(rand_x, rand_y)
            time.sleep(random.uniform(0.5, 1.0))

        # Target the slider handle with slight offset
        start_x = box["x"] + box["width"] / 2 + random.uniform(-5, 5)
        start_y = box["y"] + box["height"] / 2 + random.uniform(-5, 5)

        page.mouse.move(start_x, start_y)
        time.sleep(random.uniform(0.2, 0.5))
        page.mouse.down()

        # Try to find the track width
        track_width = 300  # Default fallback
        try:
            track = page.evaluate(
                "document.querySelector('#aliyunCaptcha-sliding-text-box').offsetWidth"
            )
            if track:
                track_width = track
        except:
            pass

        # Get action from learning manager
        action = learning_manager.get_best_action(track_width)

        end_x = start_x + track_width + action["overshoot_x"]
        end_y = start_y + action["offset_y"]

        page.mouse.move(end_x, end_y)
        time.sleep(0.1 * action["duration_factor"])
        page.mouse.up()

        return track_width, action
    except Exception as e:
        logger.error(f"Error dragging slider: {e}")
        return None, None


def click_fail_text(page):
    try:
        fail_text = page.query_selector("#aliyunCaptcha-sliding-refresh")
        if fail_text:
            fail_text.click()
            time.sleep(0.5)
    except Exception:
        pass


def page_has_news_detail(page):
    try:
        html_content = page.content()
        return (
            "别离开，为了更好的访问体验，请进行验证，通过后即可继续访问网页"
            not in html_content
        )
    except:
        return False


class BrowserManager:
    def __init__(self):
        self._camoufox = None
        self._browser = None

    def get_browser(self):
        if self._browser is None:
            logger.info("Initializing browser...")
            self._camoufox = Camoufox(screen=constrains, headless=False, humanize=True)
            self._browser = self._camoufox.__enter__()
        return self._browser

    def restart(self):
        logger.warning("Restarting browser...")
        if self._camoufox:
            try:
                self._camoufox.__exit__(None, None, None)
            except Exception as e:
                logger.error(f"Error closing browser: {e}")
        self._camoufox = None
        self._browser = None
        return self.get_browser()


browser_manager = BrowserManager()


class CaptchaSolverServicer(captcha_pb2_grpc.CaptchaSolverServicer):
    def Solve(self, request, context):
        url = request.url
        logger.info(f"Received request to solve: {url}")

        page = None
        try:
            browser = browser_manager.get_browser()
            try:
                page = browser.new_page()
            except Exception as e:
                logger.error(f"Error creating page, restarting browser: {e}")
                browser = browser_manager.restart()
                page = browser.new_page()

            page.goto(url, timeout=60000)  # 60s timeout

            # Wait loop
            attempt = 0
            while True:
                attempt += 1

                if attempt > 1 and attempt % 10 == 0:
                    logger.info(
                        f"10 failed attempts (Total: {attempt}), reopening page..."
                    )
                    try:
                        if page:
                            page.close()
                        page = browser.new_page()
                        page.goto(url, timeout=60000)
                    except Exception as e:
                        logger.error(f"Error reopening page: {e}")
                        browser = browser_manager.restart()
                        page = browser.new_page()
                        page.goto(url, timeout=60000)
                    time.sleep(3)
                    continue

                if page_has_news_detail(page):
                    logger.info("News detail found immediately.")
                    break

                logger.info(f"Attempting slider bypass... Attempt {attempt}")
                track_width, action_params = drag_slider(page)
                time.sleep(2)

                verify_result = page.evaluate(
                    """
                        () => {
                            const box = document.querySelector('#aliyunCaptcha-sliding-text-box');
                            if (!box) return null;
                            try {
                                return JSON.parse(box.innerText).verifyResult;
                            } catch {
                                return null;
                            }
                        }
                    """
                )

                if not verify_result:
                    click_fail_text(page)

                success = False
                if page_has_news_detail(page):
                    logger.info("News detail found after slider.")
                    success = True

                if track_width and action_params:
                    learning_manager.record_attempt(track_width, action_params, success)

                if success:
                    break

            if not page_has_news_detail(page):
                logger.warning("Failed to bypass captcha or load page.")
                if page:
                    page.close()
                return captcha_pb2.SolveResponse(success=False)

            # Extract cookies and UA
            cookies_list = page.context.cookies()
            cookies_map = {c["name"]: c["value"] for c in cookies_list}

            # Get User Agent
            user_agent = page.evaluate("navigator.userAgent")

            # Get Content (optional, but useful)
            content = page.content()

            # Close page
            page.close()
            page = None

            logger.info("Successfully solved and retrieved data.")
            return captcha_pb2.SolveResponse(
                success=True,
                user_agent=user_agent,
                cookies=cookies_map,
                content=content,
            )

        except Exception as e:
            logger.error(f"Exception during solve: {e}")
            if page:
                try:
                    page.close()
                except:
                    pass
            # If it looks like a browser issue, restart for next time
            if (
                "Target closed" in str(e)
                or "Connection closed" in str(e)
                or "browser" in str(e).lower()
            ):
                browser_manager.restart()
            return captcha_pb2.SolveResponse(success=False)


def serve():
    # Use 1 worker to avoid threading issues with single browser instance
    executor = futures.ThreadPoolExecutor(max_workers=1)
    executor.submit(browser_manager.get_browser)
    server = grpc.server(executor)
    captcha_pb2_grpc.add_CaptchaSolverServicer_to_server(
        CaptchaSolverServicer(), server
    )
    server.add_insecure_port("[::]:50051")
    logger.info("Server started on port 50051")
    server.start()
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
