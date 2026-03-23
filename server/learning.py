import torch
import torch.nn as nn
import torch.optim as optim
import json
import os
import random
import threading
import logging
import numpy as np

logger = logging.getLogger(__name__)

DATA_FILE = "captcha_data.json"
MODEL_FILE = "captcha_model.pth"


class CaptchaModel(nn.Module):
    def __init__(self):
        super(CaptchaModel, self).__init__()
        # Input: track_width, overshoot_x, offset_y, duration_factor
        self.fc1 = nn.Linear(4, 64)
        self.relu = nn.ReLU()
        self.fc2 = nn.Linear(64, 32)
        self.fc3 = nn.Linear(32, 1)
        self.sigmoid = nn.Sigmoid()

    def forward(self, x):
        x = self.relu(self.fc1(x))
        x = self.relu(self.fc2(x))
        x = self.sigmoid(self.fc3(x))
        return x


class LearningManager:
    def __init__(self):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model = CaptchaModel().to(self.device)
        self.optimizer = optim.Adam(self.model.parameters(), lr=0.001)
        self.criterion = nn.BCELoss()
        self.data = []
        self.lock = threading.Lock()
        self.load()

        # Background training
        self.training = False

    def load(self):
        if os.path.exists(DATA_FILE):
            try:
                with open(DATA_FILE, "r") as f:
                    self.data = json.load(f)
                logger.info(f"Loaded {len(self.data)} training samples.")
            except Exception as e:
                logger.error(f"Error loading data: {e}")

        if os.path.exists(MODEL_FILE):
            try:
                self.model.load_state_dict(
                    torch.load(MODEL_FILE, map_location=self.device)
                )
                self.model.eval()
                logger.info("Loaded existing model.")
            except Exception as e:
                logger.error(f"Error loading model: {e}")

    def save_data(self):
        with self.lock:
            with open(DATA_FILE, "w") as f:
                json.dump(self.data, f)

    def save_model(self):
        torch.save(self.model.state_dict(), MODEL_FILE)

    def record_attempt(self, track_width, params, success):
        # params: {overshoot_x, offset_y, duration_factor}
        record = {
            "track_width": track_width,
            "overshoot_x": params["overshoot_x"],
            "offset_y": params["offset_y"],
            "duration_factor": params["duration_factor"],
            "success": 1 if success else 0,
        }
        with self.lock:
            self.data.append(record)

        self.save_data()

        # Trigger training in background if enough data
        if len(self.data) > 10 and len(self.data) % 5 == 0:
            threading.Thread(target=self.train_step).start()

    def train_step(self):
        if self.training:
            return
        self.training = True
        try:
            with self.lock:
                if len(self.data) < 10:
                    return
                dataset = list(self.data)  # Copy

            # Prepare tensors
            X = []
            y = []
            for d in dataset:
                X.append(
                    [
                        d["track_width"],
                        d["overshoot_x"],
                        d["offset_y"],
                        d["duration_factor"],
                    ]
                )
                y.append([d["success"]])

            X_tensor = torch.tensor(X, dtype=torch.float32).to(self.device)
            y_tensor = torch.tensor(y, dtype=torch.float32).to(self.device)

            self.model.train()
            for _ in range(100):  # 100 epochs per trigger
                self.optimizer.zero_grad()
                outputs = self.model(X_tensor)
                loss = self.criterion(outputs, y_tensor)
                loss.backward()
                self.optimizer.step()

            self.save_model()
            logger.info(f"Training step completed. Loss: {loss.item():.4f}")
        except Exception as e:
            logger.error(f"Training error: {e}")
        finally:
            self.training = False

    def get_best_action(self, track_width):
        # Epsilon-greedy strategy for exploration
        # Explore 30% of the time initially, decay later? For now fixed.
        if random.random() < 0.3 or len(self.data) < 20:
            return self.get_random_action()

        self.model.eval()
        best_action = None
        best_score = -1

        # Generate candidates
        candidates = []
        for _ in range(50):
            candidates.append(self.get_random_action())

        with torch.no_grad():
            for action in candidates:
                input_tensor = torch.tensor(
                    [
                        [
                            track_width,
                            action["overshoot_x"],
                            action["offset_y"],
                            action["duration_factor"],
                        ]
                    ],
                    dtype=torch.float32,
                ).to(self.device)
                score = self.model(input_tensor).item()
                if score > best_score:
                    best_score = score
                    best_action = action

        logger.info(f"Model selected action with score {best_score:.2f}")
        return best_action

    def get_random_action(self):
        return {
            "overshoot_x": random.randint(5, 35),
            "offset_y": random.uniform(-5, 5),
            "duration_factor": random.uniform(0.1, 1.5),
        }


learning_manager = LearningManager()
