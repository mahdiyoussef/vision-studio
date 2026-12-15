#!/bin/bash
set -e

echo "==========================================="
echo "   Building VisionStudio Docker Images     "
echo "==========================================="

echo "-> Building Python API Backend Image..."
docker build -t vision_studio_backend --target studio -f Dockerfile .

echo "-> Building React Frontend Image..."
docker build -t vision_studio_frontend -f apps/frontend/Dockerfile .

echo "==========================================="
echo "   Build Complete!                         "
echo "==========================================="
