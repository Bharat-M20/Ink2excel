"""Train the optional isolated-digit reader with the MNIST training split.

Use torch 2.8 CPU, numpy and onnx. Supply a local copy of the Keras mnist.npz.
Test images are not used for fitting.
"""
from pathlib import Path
import sys
import numpy as np
import torch
from torch import nn


def train(path):
    torch.set_num_threads(2)
    torch.manual_seed(12)
    data = np.load(path)
    images = torch.from_numpy(data["x_train"]).float().unsqueeze(1) / 255
    labels = torch.from_numpy(data["y_train"]).long()
    model = nn.Sequential(
        nn.Conv2d(1, 12, 5, padding=2), nn.ReLU(), nn.MaxPool2d(2),
        nn.Conv2d(12, 24, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
        nn.Flatten(), nn.Linear(24 * 7 * 7, 64), nn.ReLU(), nn.Dropout(.2),
        nn.Linear(64, 10),
    )
    optimizer = torch.optim.Adam(model.parameters(), lr=.002)
    for epoch in range(5):
        for indices in torch.randperm(len(images)).split(256):
            # Include off-center examples like a digit isolated from a wider cell.
            shifts = torch.randint(-2, 3, (2,)).tolist()
            batch = torch.roll(images[indices], shifts, dims=(2, 3))
            loss = nn.functional.cross_entropy(model(batch), labels[indices])
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
        print(f"Finished epoch {epoch+1}", flush=True)
    model.eval()
    dest = Path(__file__).resolve().parents[1] / "ink2excel/resources/ocr/digits.onnx"
    torch.onnx.export(nn.Sequential(model, nn.Softmax(dim=1)), images[:1],
                      str(dest), opset_version=17, input_names=["digit"], dynamo=False)


if __name__ == "__main__":
    train(sys.argv[1])
