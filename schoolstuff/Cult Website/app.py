from pathlib import Path

from flask import Flask, render_template, send_from_directory

app = Flask(__name__)


@app.route('/img/<path:filename>')
def img_file(filename):
    return send_from_directory(Path(app.root_path) / 'img', filename)


@app.route('/')
def hello_world():
    return render_template("ecoterrorist.html")# put application's code here

@app.route('/TRUEAGARTHINIAN.html')
def TRUE():
    return render_template("TRUEAGARTHINIAN.html")# put application's code here


@app.route('/CALLTOARMS.html')
def TRUth():
    return render_template("CALLTOARMS.html")# put application's code here

@app.route('/CALLALEOCALLALEO.html')
def TRUtth():
    return render_template("CALLALEOCALLALEO.html")# put applicat


if __name__ == '__main__':
    app.run()
