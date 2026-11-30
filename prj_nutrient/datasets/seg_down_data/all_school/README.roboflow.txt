
All School - v1 2024-12-16 3:11pm
==============================

This dataset was exported via roboflow.com on December 16, 2024 at 6:11 AM GMT

Roboflow is an end-to-end computer vision platform that helps you
* collaborate with your team on computer vision projects
* collect & organize images
* understand and search unstructured image data
* annotate, and create datasets
* export, train, and deploy computer vision models
* use active learning to improve your dataset over time

For state of the art Computer Vision training notebooks you can use with this dataset,
visit https://github.com/roboflow/notebooks

To find over 100k other datasets and pre-trained models, visit https://universe.roboflow.com

The dataset includes 1998 images.
Dishes-tray are annotated in YOLOv11 format.

The following pre-processing was applied to each image:
* Auto-orientation of pixel data (with EXIF-orientation stripping)
* Resize to 640x640 (Stretch)

The following augmentation was applied to create 3 versions of each source image:
* 50% probability of horizontal flip
* 50% probability of vertical flip
* Random rotation of between -21 and +21 degrees
* Random shear of between -17° to +17° horizontally and -20° to +20° vertically
* Random Gaussian blur of between 0 and 1.3 pixels
* Salt and pepper noise was applied to 0.85 percent of pixels


