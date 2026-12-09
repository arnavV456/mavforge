// Loads Main.qml with the mock QGC modules, waits, and saves a screenshot.
// Usage: harness <qml dir> <spec.json> <out.png> <msecs>
#include <QtCore/QFile>
#include <QtCore/QTimer>
#include <QtGui/QGuiApplication>
#include <QtGui/QImage>
#include <QtQml/QQmlApplicationEngine>
#include <QtQml/QQmlContext>
#include <QtQuick/QQuickWindow>
#include <cstdio>

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    if (argc < 5) return 2;
    QFile spec(QString::fromLocal8Bit(argv[2]));
    if (!spec.open(QIODevice::ReadOnly)) return 3;
    int failures = 0;
    qInstallMessageHandler([](QtMsgType t, const QMessageLogContext &, const QString &msg) {
        std::fprintf(stderr, "%s: %s\n", t >= QtWarningMsg ? "QML-WARNING" : "info", qPrintable(msg));
    });
    QQmlApplicationEngine engine;
    engine.addImportPath(QString::fromLocal8Bit(argv[1]));
    engine.rootContext()->setContextProperty("mockSpec", QString::fromUtf8(spec.readAll()));
    QObject::connect(&engine, &QQmlApplicationEngine::warnings, [&](const QList<QQmlError> &errs) {
        for (const auto &e : errs) { std::fprintf(stderr, "QML-ERROR: %s\n", qPrintable(e.toString())); failures++; }
    });
    engine.load(QUrl::fromLocalFile(QString::fromLocal8Bit(argv[1]) + "/Main.qml"));
    if (engine.rootObjects().isEmpty()) return 4;
    auto *win = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    QTimer::singleShot(atoi(argv[4]), [&]() {
        win->grabWindow().save(QString::fromLocal8Bit(argv[3]));
        app.exit(failures ? 5 : 0);
    });
    return app.exec();
}
