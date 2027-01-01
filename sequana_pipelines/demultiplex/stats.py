#
#  This file is part of Sequana software
#
#  Copyright (c) 2019-2022 - Sequana Development Team
#
#  Distributed under the terms of the 3-clause BSD license.
#  The full license is in the LICENSE file, distributed with this software.
#
#  website: https://github.com/sequana/sequana
#  documentation: http://sequana.readthedocs.io
#
##############################################################################
"""Quality control of an Illumina demultiplexing.

bcl2fastq converts the raw output of a sequencer into one FASTQ file per sample,
and reports what it did in a ``Stats.json`` file. :class:`StatsFile` reads that
file to summarise and plot the number of reads per lane and per sample.
"""
import json

import colorlog

from sequana.lazy import pandas as pd
from sequana.lazy import pylab

logger = colorlog.getLogger(__name__)


__all__ = ["StatsFile"]


class StatsFile(object):
    """Read the ``Stats.json`` file of bcl2fastq and plot quality controls.

    A sequencing run is made of one or more lanes. Each read carries a barcode (the
    index), which bcl2fastq compares with the sample sheet to assign the read to a
    sample. The reads that match no sample are *undetermined*; a large fraction of
    them usually reveals a wrong barcode in the sample sheet.
    :meth:`plot_unknown_barcodes` helps to find which one.

    The counts are the ``NumberReads`` of bcl2fastq, that is clusters: a pair of
    reads counts once in a paired-end run.

    Parameters
    ----------
    filename : str, optional
        Path of the ``Stats.json`` file, found in the output directory of bcl2fastq
        under ``Stats/``.

    Attributes
    ----------
    data : dict
        The content of the file.

    See Also
    --------
    sequana.iem.SampleSheet : check the sample sheet given to bcl2fastq.

    Examples
    --------
    A reduced file with one lane and two samples:

    >>> import json, os, tempfile
    >>> from sequana_pipelines.demultiplex.stats import StatsFile
    >>> content = {
    ...     "ConversionResults": [
    ...         {
    ...             "LaneNumber": 1,
    ...             "DemuxResults": [
    ...                 {"SampleId": "A", "NumberReads": 600},
    ...                 {"SampleId": "B", "NumberReads": 300},
    ...             ],
    ...             "Undetermined": {"NumberReads": 100},
    ...         }
    ...     ],
    ...     "UnknownBarcodes": [{"Lane": 1, "Barcodes": {"GGGGGG": 60, "ACGTAC": 30}}],
    ... }
    >>> directory = tempfile.mkdtemp()
    >>> filename = os.path.join(directory, "Stats.json")
    >>> with open(filename, "w") as fout:
    ...     json.dump(content, fout)
    >>> stats = StatsFile(filename)

    The number of reads per lane and sample:

    >>> stats.get_data_reads()
       lane          name  count
    0     1             A    600
    1     1             B    300
    2     1  Undetermined    100

    The same as a text report:

    >>> summary = os.path.join(directory, "summary.txt")
    >>> stats.to_summary_reads(summary)
    >>> with open(summary) as fin:
    ...     print(", ".join(" ".join(line.split()) for line in fin))
    Lane Sample NumberReads, 1 A 600, 1 B 300, 1 Total 900, 1 Undetermined 100

    The most frequent barcodes found in no sample:

    >>> stats.plot_unknown_barcodes(N=2)["Lane 1"].to_dict()
    {'ACGTAC': 30, 'GGGGGG': 60}

    The plots:

    >>> table = stats.barplot_summary(os.path.join(directory, "summary.png"))
    >>> table.loc[1].to_dict()
    {'Determined': 900, 'Undetermined': 100}
    >>> stats.barplot_per_sample(filename=os.path.join(directory, "samples.png"))
    >>> stats.barplot(filename=os.path.join(directory, "lane{}.png"))
    >>> sorted(os.listdir(directory))
    ['Stats.json', 'lane1.png', 'samples.png', 'summary.png', 'summary.txt']
    """

    def __init__(self, filename="Stats.json"):
        with open(filename) as fh:
            self.data = json.load(fh)

    def to_summary_reads(self, filename):
        """Write the number of reads of each lane and sample in a text file.

        The columns are ``Lane``, ``Sample`` and ``NumberReads``. Each lane ends with a
        ``Total`` row, the sum over its samples, and an ``Undetermined`` row if the file
        reports undetermined reads. Lanes are numbered 1, 2, ... in the order of the
        file.

        Parameters
        ----------
        filename : str
            Output file, overwritten if it exists.
        """
        with open(filename, "w") as fh:
            fh.write("%4s %32s %16s\n" % ("Lane", "Sample", "NumberReads"))
            for i, lane in enumerate(self.data["ConversionResults"]):
                total = 0
                for this in lane["DemuxResults"]:
                    fh.write("%4s %32s %16s\n" % (i + 1, this["SampleId"], this["NumberReads"]))
                    total += this["NumberReads"]
                fh.write("%4s %32s %16s\n" % (i + 1, "Total", total))
                try:
                    fh.write("%4s %32s %16s\n" % (i + 1, "Undetermined", lane["Undetermined"]["NumberReads"]))
                except:
                    pass

    def get_data_reads(self):
        """Return the number of reads per lane and sample.

        Returns
        -------
        pandas.DataFrame
            The columns are ``lane``, ``name`` and ``count``. Each lane has one row per
            sample and one ``Undetermined`` row, with 0 if the file reports none. A lane
            whose samples hold no read at all also has a ``Determined`` row with 0, so
            that it appears in the plots.

        Notes
        -----
        The ``lane`` of the sample rows is the ``LaneNumber`` of the file, while that of
        the ``Undetermined`` rows is the rank of the lane (1, 2, ...). The two agree
        when the file starts at lane 1 with no gap.
        """
        lanes = []
        names = []
        reads = []

        for i, lane in enumerate(self.data["ConversionResults"]):
            total = 0
            for this in lane["DemuxResults"]:
                lanes.append(lane["LaneNumber"])
                names.append(this["SampleId"])
                reads.append(this["NumberReads"])
                total += this["NumberReads"]

            # if only undetermined (no sample sheet), no data should be found
            # meaning that there is 0 determined and no names associated
            # so we call it determined and store 0
            if total == 0:
                assert total == 0
                names.append("Determined")
                reads.append(0)
                lanes.append(lane["LaneNumber"])

            if "Undetermined" in lane:
                names.append("Undetermined")
                lanes.append(i + 1)
                reads.append(lane["Undetermined"]["NumberReads"])
            else:
                names.append("Undetermined")
                lanes.append(i + 1)
                reads.append(0)
        # print(lanes, names, reads)

        df = pd.DataFrame({"lane": lanes, "name": names, "count": reads})
        return df

    def barplot(self, filename="lane{}_status.png", lanes=None):
        """Plot the reads of each lane, one figure per lane.

        Each sample is a blue bar, followed by a bar for the undetermined reads. The
        colour of the latter compares them with the number of reads assigned to samples:
        green below 20%, orange below 50%, red otherwise.

        Parameters
        ----------
        filename : str, optional
            Name of the PNG files, with ``{}`` standing for the lane number.
        lanes : list of int, optional
            Lanes to plot; all of them by default.
        """
        df = self.get_data_reads()
        if lanes is None:
            lanes = df.lane.unique()

        for lane in lanes:
            pylab.clf()
            query = "lane==@lane and name!='Undetermined'"
            counts = df.query(query)["count"]
            total = counts.sum()
            L = len(counts)

            query = "lane==@lane and name=='Undetermined'"
            under = df.query(query)["count"].sum()
            if total > 0:
                pylab.bar(range(L), counts, color="b", label="reads")

            if total == 0:
                color = "red"
            else:
                if 100 * under / total < 20:
                    color = "green"
                elif 100 * under / total < 50:
                    color = "orange"
                else:
                    color = "red"

            pylab.bar(range(L, L + 1), under, color=color, label="undetermined")
            pylab.xticks([])
            pylab.ylabel("Number of reads")
            try:
                pylab.legend(loc="lower left")
            except:
                pass
            pylab.title("Lane {}".format(lane))
            pylab.savefig(filename.format(lane), dpi=200)

    def barplot_per_sample(self, alpha=0.5, width=0.8, filename=None):
        """Plot the reads of each sample, all lanes together.

        Horizontal bars, with the undetermined reads in red. Counts are given in
        millions if they exceed one million. Sample names are shown for fewer than 100
        bars. The plotted tables are kept in the ``all_data`` and ``under`` attributes.

        Parameters
        ----------
        alpha : float, optional
            Transparency of the bars.
        width : float, optional
            Thickness of the bars.
        filename : str, optional
            If given, save the figure in this file.
        """
        df = self.get_data_reads()

        # this is ugly but will do the job for now
        under = df.query("name=='Undetermined'")
        others = df.query("name!='Undetermined'")

        # we group all lanes
        under = under.groupby("name").sum().reset_index()
        others = others.groupby("name").sum().reset_index()

        under = under[["name", "count"]].set_index("name")
        others = others[["name", "count"]].set_index("name")

        all_data = others.sort_index(ascending=False)
        all_data.columns = ["samples"]

        # appended at the end
        all_data.loc["undetermined"] = 0

        # revert back
        all_data = all_data.loc[::-1]

        # just for legend
        under.columns = ["undetermined"]
        if all_data.sum().min() > 1e6:
            all_data /= 1e6
            under /= 1e6
            M = True
        else:
            M = False

        all_data.plot(kind="barh", alpha=alpha, zorder=1, width=width, ec="k")

        under.plot(
            kind="barh",
            alpha=alpha,
            color="red",
            ax=pylab.gca(),
            zorder=1,
            width=width,
            ec="k",
        )
        self.all_data = all_data
        self.under = under
        if len(all_data) < 100:
            pylab.yticks(range(len(all_data)), all_data.index)
        pylab.ylim([0.5, len(all_data) + 0.5])

        pylab.legend()
        pylab.grid(True, zorder=-1)
        if M:
            pylab.xlabel("Number of reads (M)")
        else:
            pylab.xlabel("Number of reads")
        try:
            pylab.gcf().set_layout_engine("tight")
        except:
            pass
        if filename:
            pylab.savefig(filename, dpi=200)

    def barplot_summary(self, filename=None, color=["green", "red"], alpha=0.8):
        """Plot the determined and undetermined reads of each lane.

        One horizontal stacked bar per lane.

        Parameters
        ----------
        filename : str, optional
            If given, save the figure in this file.
        color : list, optional
            Colours of the determined and undetermined parts.
        alpha : float, optional
            Transparency of the bars.

        Returns
        -------
        pandas.DataFrame
            One row per lane, with the columns ``Determined`` and ``Undetermined``. The
            counts are divided by one million if they exceed it.
        """
        df = self.get_data_reads()
        under = df.query("name=='Undetermined'")

        total = df.query("name!='Undetermined'")
        total = total.groupby("lane").sum().reset_index()
        total["name"] = "Determined"

        df = pd.concat([under, total])  # sort=True)

        df = df.pivot(index="lane", columns="name", values="count")
        df = df[["Determined", "Undetermined"]]
        if df.sum().min() > 1e6:
            df /= 1e6
            df.plot.barh(stacked=True, color=color, alpha=alpha, ec="k")
            pylab.xlabel("Number of reads (M)")
        else:
            df.plot.barh(stacked=True, color=color, alpha=alpha, ec="k")
            pylab.xlabel("Number of reads")
        pylab.legend()

        if filename:
            pylab.savefig(filename, dpi=200)
        return df

    def plot_unknown_barcodes(self, N=20):
        """Return the most frequent barcodes that match no sample.

        The barcodes are ranked by their number of reads summed over the lanes. A
        frequent one that looks like a barcode of the sample sheet (a typo, a reverse
        complement, a swapped dual index) suggests an error in the sample sheet. Runs of
        ``G`` mostly come from clusters without an index signal on two-colour
        instruments.

        A bar plot is drawn in a new figure, with a dashed line at the median number
        of reads of the samples. The figure is left open, so that it can be shown
        or saved with ``pylab.savefig``.

        Parameters
        ----------
        N : int, optional
            Number of barcodes to keep.

        Returns
        -------
        pandas.DataFrame
            One row per barcode, the most frequent last, and one column per lane.

        Raises
        ------
        KeyError
            If the file has no ``UnknownBarcodes`` section.
        """
        ub = self.data["UnknownBarcodes"]
        df = pd.DataFrame({x["Lane"]: x["Barcodes"] for x in ub})
        if "unknown" in df.index and len(df) == 1:
            df.loc["known"] = [0 for i in df.columns]

        # if data is made of undetermined only, the dataframe is just made of
        # N lanes with one entry : unknown
        S = df.sum(axis=1).sort_values(ascending=False).index[0:N]
        data = df.loc[S][::-1]
        # print(data)

        data.columns = ["Lane {}".format(x) for x in data.columns]
        from matplotlib import rcParams

        rcParams["axes.axisbelow"] = True
        pylab.figure(figsize=(10, 8))
        ax = pylab.gca()
        data.plot(kind="barh", width=1, ec="k", ax=ax)
        rcParams["axes.axisbelow"] = False
        pylab.xlabel("Number of reads", fontsize=12)
        pylab.ylabel("")
        pylab.grid(True)
        pylab.legend(
            ["Lane {}".format(x) for x in range(1, len(df.columns) + 1)],
            loc="lower right",
        )

        # here we plot a vertical line corresponding to the median of reads
        # found in determined indices

        try:
            N = self.get_data_reads().query('name!="Undetermined"')["count"].median()
            pylab.axvline(N, ls="--", color="r")
        except:
            pass

        try:
            pylab.gcf().set_layout_engine("tight")
        except Exception as err:
            print(err)
        return data
