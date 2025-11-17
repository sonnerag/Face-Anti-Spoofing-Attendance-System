#!/bin/bash
# Script to push the project to GitHub
# 
# Instructions:
# 1. Go to https://github.com and create a new repository
# 2. Copy the repository URL (e.g., https://github.com/username/repo-name.git)
# 3. Run this script with the repository URL as an argument:
#    ./push_to_github.sh https://github.com/username/repo-name.git
#
# Or manually run the commands below after setting up the remote

if [ -z "$1" ]; then
    echo "Usage: ./push_to_github.sh <repository-url>"
    echo ""
    echo "Example: ./push_to_github.sh https://github.com/username/multi-face-anti-spoof.git"
    echo ""
    echo "To create a repository on GitHub:"
    echo "1. Go to https://github.com/new"
    echo "2. Enter a repository name"
    echo "3. Choose public or private"
    echo "4. DO NOT initialize with README, .gitignore, or license (we already have these)"
    echo "5. Click 'Create repository'"
    echo "6. Copy the repository URL and run this script with it"
    exit 1
fi

REPO_URL="$1"

echo "Adding remote origin..."
git remote add origin "$REPO_URL" 2>/dev/null || git remote set-url origin "$REPO_URL"

echo "Pushing to GitHub..."
git push -u origin master

if [ $? -eq 0 ]; then
    echo ""
    echo "✅ Successfully pushed to GitHub!"
    echo "Your repository is now available at: $REPO_URL"
else
    echo ""
    echo "❌ Push failed. Please check:"
    echo "1. The repository URL is correct"
    echo "2. You have authentication set up (SSH key or personal access token)"
    echo "3. You have write access to the repository"
fi

